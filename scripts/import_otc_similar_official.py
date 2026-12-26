#!/usr/bin/env python3
"""
公式データ取り込み係。

厚生労働省が公表している「OTC類似薬の一部保険外療養」の対象医薬品リスト（Excel）を取りに行き、
サイトの処方薬データ（data/otc-similar-items.json）と比べて、違いを報告する。apply のときは
サイトのデータを公式リストに置き換える。

  制度ページ: https://www.mhlw.go.jp/stf/seisakunitsuite/bunya/kenkou_iryou/iryouhoken/juuyou/otc.html
  使う Excel : ページ内のリンクのうち、「品名・成分名・規格・薬価」の見出しを持つシート（対象医薬品リスト）

やること:
  1. 制度ページを開き、Excel のリンクを全部たどって「対象医薬品リスト」を見つける（ファイル名は決め打ちしない）
  2. Excel を data/mhlw/otc-similar-list.xlsx に保存（あとで人が見比べられるように原本を残す）
  3. 1行＝1品目として読み、サイトの成分番号（lib/otc-similar-77.ts の no）に結びつける
  4. 今のサイトのデータと比べる: 増えた品目・消えた品目・薬価が変わった品目・サイトの77成分に無い成分
  5. report: 結果を表示するだけ / apply: data/otc-similar-items.json を公式リストの内容で書き換える

読めなかったとき（ページが開けない、Excel が見つからない、行数が極端に少ない）は何も書き換えずに失敗で終わる。

使い方:
  python scripts/import_otc_similar_official.py            # report（書き換えない）
  python scripts/import_otc_similar_official.py --apply    # 書き換える
  python scripts/import_otc_similar_official.py --xlsx data/mhlw/otc-similar-list.xlsx   # 保存済みの Excel で試す
"""
import argparse
import hashlib
import io
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scraper"))
import build_otc_similar_items as base  # noqa: E402  成分番号・別名・絞り込みの決まりを共有する

PAGE = "https://www.mhlw.go.jp/stf/seisakunitsuite/bunya/kenkou_iryou/iryouhoken/juuyou/otc.html"
UA = "Mozilla/5.0 (compatible; kusuri-compass-bot/1.0; +https://www.kusuri-compass.com/about/)"
ITEMS_JSON = ROOT / "data" / "otc-similar-items.json"
RAW_XLSX = ROOT / "data" / "mhlw" / "otc-similar-list.xlsx"
REPORT_MD = ROOT / "official_import_report.md"
JST = timezone(timedelta(hours=9))
MIN_ROWS = 800   # これより少なければ読み違いとみなして止める（2027年3月時点は1,042品目）
NEED = ("YJコード", "品名", "成分名", "規格", "薬価")
nfkc = base.nfkc


def head(cell) -> str:
    return re.sub(r"\s+", "", nfkc(cell))


def find_list_sheet(content: bytes):
    """Excel の中から「対象医薬品リスト」のシートを探し、(見出しの位置, 行) を返す。無ければ None"""
    from openpyxl import load_workbook
    try:
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception:
        return None
    for ws in wb.worksheets:
        rows = list(ws.iter_rows(values_only=True))
        for i, row in enumerate(rows[:6]):
            hs = [head(c) for c in row]
            if all(any(h == n for h in hs) for n in NEED) and any("4分の1" in h for h in hs):
                idx = {n: hs.index(n) for n in NEED}
                idx["コード"] = next((j for j, h in enumerate(hs) if "薬価基準収載" in h), idx["YJコード"])
                idx["メーカー名"] = next((j for j, h in enumerate(hs) if h == "メーカー名"), None)
                idx["4分の1"] = next(j for j, h in enumerate(hs) if "4分の1" in h)
                return ws.title, idx, rows[i + 1:]
    return None


def download() -> tuple[bytes, str]:
    import requests
    from bs4 import BeautifulSoup
    r = requests.get(PAGE, headers={"User-Agent": UA, "Accept-Language": "ja"}, timeout=60)
    r.raise_for_status()
    r.encoding = r.apparent_encoding
    soup = BeautifulSoup(r.text, "lxml")
    urls = []
    for a in soup.find_all("a", href=True):
        u = urljoin(PAGE, a["href"])
        if re.search(r"\.xlsx(\?|$)", u, re.I) and u not in urls:
            urls.append(u)
    print(f"[official] 制度ページの Excel リンク {len(urls)}件")
    for u in urls:
        x = requests.get(u, headers={"User-Agent": UA}, timeout=120)
        if x.status_code != 200 or len(x.content) > 3_000_000:
            continue
        if find_list_sheet(x.content):
            print(f"[official] 対象医薬品リスト: {u}")
            return x.content, u
    sys.exit("ERROR: 制度ページから「対象医薬品リスト」の Excel を見つけられませんでした（ページの作りが変わった可能性）")


def route_of(yj: str) -> str:
    """YJコードの5〜7桁目（投与経路および成分）から区分を決める: 001〜399 内用薬 / 400〜699 注射薬 / 700〜 外用薬"""
    m = re.match(r"^\d{4}(\d{3})", yj)
    if not m:
        return ""
    n = int(m.group(1))
    return "内用薬" if n < 400 else ("注射薬" if n < 700 else "外用薬")


def to_float(v):
    try:
        return round(float(str(v).replace(",", "")), 2)
    except (TypeError, ValueError):
        return None


def read_official(content: bytes) -> list[dict]:
    found = find_list_sheet(content)
    if not found:
        sys.exit("ERROR: Excel に「対象医薬品リスト」のシートがありません")
    title, idx, rows = found
    out, seen = [], set()
    for r in rows:
        yj = nfkc(r[idx["YJコード"]]) if len(r) > idx["YJコード"] else ""
        name = nfkc(r[idx["品名"]]) if len(r) > idx["品名"] else ""
        if not re.match(r"^\d{7}[A-Z]\d{4}$", yj) or not name or yj in seen:
            continue
        seen.add(yj)
        maker = nfkc(r[idx["メーカー名"]]) if idx["メーカー名"] is not None else ""
        out.append({
            "code": yj,
            "base_code": nfkc(r[idx["コード"]]),
            "name": name,
            "maker": "" if "統一名" in maker else maker,
            "ingredient": nfkc(r[idx["成分名"]]),
            "spec": nfkc(r[idx["規格"]]),
            "route": route_of(yj),
            "price": to_float(r[idx["薬価"]]),
            "surcharge": to_float(r[idx["4分の1"]]),
        })
    print(f"[official] シート「{title}」から {len(out)}品目")
    return out


def assign_no(official: list[dict], current: list[dict], defs: list[dict]):
    """公式の各品目に、サイトの成分番号（no）を付ける。付けられなかった品目は unmatched に入れる"""
    by_code = {i["code"]: i for i in current}
    matched, unmatched = [], []
    for o in official:
        cur = by_code.get(o["code"]) or by_code.get(o["base_code"])
        cands = [d for d in defs if base.ingredient_matches(d, o["ingredient"]) and o["route"] in base.ROUTES.get(d["no"], [])]
        if len(cands) > 1:
            target = o["name"] + " " + o["spec"]
            keep = []
            for d in cands:
                f = base.NAME_FILTERS.get(d["no"]) or {}
                if f.get("include") and not re.search(f["include"], target):
                    continue
                if f.get("exclude") and re.search(f["exclude"], target):
                    continue
                keep.append(d)
            cands = keep
        if len(cands) == 1:
            no = cands[0]["no"]
        elif cur and any(d["no"] == cur["no"] for d in (cands or defs)):
            no = cur["no"]          # 成分名では決めきれないが、今のサイトで同じコードに付いている番号がある
        else:
            unmatched.append(o)
            continue
        matched.append({
            "no": no, "code": o["code"], "name": o["name"], "maker": o["maker"], "ingredient": o["ingredient"],
            "spec": o["spec"], "route": o["route"], "price": o["price"], "surcharge": o["surcharge"],
            "kind": (cur or {}).get("kind") or ("その他" if not o["maker"] else ""),
            "expiry": (cur or {}).get("expiry", ""),
        })
    return matched, unmatched


def fill_kind(items: list[dict]) -> None:
    """先発・後発の区別は公式リストに無い。薬価基準のリスト（data/yakka）にあればそこから、無ければ空のまま"""
    try:
        rows, _ = base.load_rows(base.XLSX_DIR)
    except SystemExit:
        return
    kind = {}
    for r in rows:
        kind[r["code"]] = "先発" if r["brand"] else ("後発" if r["generic"] else "その他")
        kind.setdefault(("name", r["name"]), kind[r["code"]])
    for it in items:
        it["kind"] = kind.get(it["code"]) or kind.get(("name", it["name"])) or it["kind"] or "その他"


def diff(current: list[dict], new: list[dict]):
    cur = {i["code"]: i for i in current}
    nxt = {i["code"]: i for i in new}
    added = [nxt[c] for c in nxt if c not in cur]
    removed = [cur[c] for c in cur if c not in nxt]
    price = [(cur[c], nxt[c]) for c in nxt if c in cur and cur[c]["price"] != nxt[c]["price"]]
    return added, removed, price


def write_report(meta: dict, official, matched, unmatched, added, removed, price, defs, applied: bool) -> str:
    ings = sorted({o["ingredient"] for o in official})
    used_no = {m["no"] for m in matched}
    empty = [d for d in defs if d["no"] not in used_no]
    L = [f"## 公式データ取り込み係の結果（{meta['fetched'][:10]}）", "",
         f"- 厚生労働省の対象医薬品リスト: **{len(official)}品目**・成分名 {len(ings)}種（[Excel]({meta['url']})）",
         f"- サイトの今のデータ: {meta['current_total']}品目 → 取り込み後 **{len(matched)}品目**" + ("（書き換えました）" if applied else "（まだ書き換えていません）"),
         f"- 増える品目 {len(added)}・消える品目 {len(removed)}・薬価が変わる品目 {len(price)}・番号を付けられなかった品目 {len(unmatched)}", ""]

    def sample(rows, fmt, n=12):
        out = [f"  - {fmt(r)}" for r in rows[:n]]
        if len(rows) > n:
            out.append(f"  - ほか {len(rows) - n}件")
        return out
    if unmatched:
        L += ["### ⚠️ サイトの77成分に結びつけられなかった品目（取り込んでいません）", "",
              "公式リストにあるのに、サイトの成分一覧（`lib/otc-similar-77.ts`）に当てはまる成分がありません。成分の追加・名前の違いの可能性があります。", ""]
        by = {}
        for o in unmatched:
            by.setdefault((o["ingredient"], o["route"]), []).append(o)
        for (ing, route), rows in sorted(by.items()):
            L.append(f"- **{ing}**（{route}）{len(rows)}品目: " + "、".join(r["name"] for r in rows[:4]) + ("…" if len(rows) > 4 else ""))
        L.append("")
    if empty:
        L += ["### ⚠️ サイトにあるのに、公式リストに1品目も無い成分", ""] + [f"- No.{d['no']} {d['name']}" for d in empty] + [""]
    if added:
        L += [f"### 増える品目（{len(added)}）", ""] + sample(added, lambda r: f"{r['name']}（{r['ingredient']}・{r['spec']}・薬価{r['price']}円）") + [""]
    if removed:
        L += [f"### 消える品目（{len(removed)}）", "", "サイトにはあるが公式リストに無い品目です。上乗せ料金の対象ではないので、ページから外れます。", ""] \
             + sample(removed, lambda r: f"{r['name']}（{r['ingredient']}・{r['spec']}）") + [""]
    if price:
        L += [f"### 薬価が変わる品目（{len(price)}）", ""] + sample(price, lambda p: f"{p[1]['name']}: {p[0]['price']}円 → {p[1]['price']}円") + [""]
    if not (added or removed or price or unmatched):
        L += ["サイトのデータは公式リストと同じです。変更はありません。", ""]
    text = "\n".join(L) + "\n"
    REPORT_MD.write_text(text, encoding="utf-8")
    return text


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--xlsx", default="")
    ap.add_argument("--url", default="", help="--xlsx のときに記録する取得元URL")
    a = ap.parse_args()

    if a.xlsx:
        content, url = Path(a.xlsx).read_bytes(), (a.url or "（保存済みの Excel）")
    else:
        content, url = download()
    official = read_official(content)
    if len(official) < MIN_ROWS:
        sys.exit(f"ERROR: 読めた品目が {len(official)} 件しかありません（{MIN_ROWS}件以上のはず）。書き換えずに終わります")

    data = json.loads(ITEMS_JSON.read_text(encoding="utf-8"))
    current = data["items"]
    defs = base.parse_ts_definitions(base.TS_FILE)
    matched, unmatched = assign_no(official, current, defs)
    fill_kind(matched)
    rank = {"先発": 0, "後発": 1, "その他": 2}
    matched.sort(key=lambda x: (x["no"], rank.get(x["kind"], 3), -(x["price"] or 0), x["name"]))
    added, removed, price = diff(current, matched)

    now = datetime.now(JST)
    meta = {"url": url, "fetched": now.isoformat(timespec="seconds"), "sha256": hashlib.sha256(content).hexdigest(),
            "rows": len(official), "current_total": len(current)}
    changed = bool(added or removed or price) or data.get("source") != "mhlw-official"
    if a.apply and changed:
        RAW_XLSX.parent.mkdir(parents=True, exist_ok=True)
        if not RAW_XLSX.exists() or RAW_XLSX.read_bytes() != content:
            RAW_XLSX.write_bytes(content)
        data.update({
            "generated_at": meta["fetched"],
            "source": "mhlw-official",
            "official": {k: meta[k] for k in ("url", "fetched", "sha256", "rows")},
            "note": "厚生労働省「OTC類似薬の一部保険外療養」の対象医薬品リスト（Excel）を取り込んだもの。品名・規格・薬価・4分の1の額は公式リストの値。"
                    "成分番号（no）と先発・後発の区別は当サイトで付けている。",
            "total": len(matched),
            "items": matched,
        })
        ITEMS_JSON.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(write_report(meta, official, matched, unmatched, added, removed, price, defs, applied=bool(a.apply and changed)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
