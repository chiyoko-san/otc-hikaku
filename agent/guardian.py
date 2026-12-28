#!/usr/bin/env python3
"""
guardian.py — 見張りエージェント（間違いを出さないための守り）

成長エージェント（agent/growth.py）が「人を増やす」攻めなら、こちらは守り。3つの仕事を1本にまとめた。

  1) watch  制度ウォッチ（毎朝）
       厚労省のページを見て、上乗せ料金（OTC類似薬の一部保険外療養）・薬価・市販薬の区分に関わる
       新しいお知らせを見つけ、「サイトのどこを直すか」まで書く。
       あわせて、厚労省の制度ページとサイトの記述（lib/otc-similar-77.ts など）が食い違っていないかを突き合わせる。
  2) audit  データ監査（毎週日曜）
       検索に出している薬ページを毎週抜き取り、製品名・成分・区分・効能を PMDA の添付文書と突き合わせる。
       全件の整合（区分が未取得の件数など）も数え、前の週との差を出す。
  3) ux     使いやすさ（毎週日曜）
       本番サイトをスマホ幅で開き、切れているリンク・横はみ出し・小さすぎる文字や押しにくいボタンを探す。
       代表ページの画面を Claude に見せ、「70代が片手のスマホで見たときに迷う所」を挙げさせる。

  report  上の結果を「今ある課題」「解決策」「確認したこと」の3項目だけの Issue にする（ラベル guardian）。
          毎朝は、制度に動きがあった日だけ Issue を立てる。日曜は必ず1本立てる。

このエージェントはサイトのコードもデータも書き換えない（見つけて知らせるだけ）。
覚え書き（どのお知らせを見たか・どの薬を調べたか）は agent/store.py 経由で Supabase Storage に置く。

使い方:
  python agent/guardian.py watch [--dry]
  python agent/guardian.py audit [--sample 150] [--dry]
  python agent/guardian.py ux [--sample 18] [--base URL]
  python agent/guardian.py report --kind daily|weekly [--no-post]

必要な Secrets（すべて既存）: ANTHROPIC_API_KEY、SUPABASE_URL、SUPABASE_SERVICE_KEY
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import difflib
import hashlib
import json
import os
import random
import re
import sys
import time
import unicodedata
import urllib.parse
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "agent"))
sys.path.insert(0, str(ROOT / "scraper"))
sys.path.insert(0, str(ROOT / "scripts"))
import store  # noqa: E402

SITE = os.environ.get("SITE_URL", "https://www.kusuri-compass.com").rstrip("/")
OUT_DIR = ROOT / "agent" / "out" / "guardian"
SOURCES = ROOT / "data" / "guardian" / "sources.json"
STATE_KEY = "guardian/state.json"
MODEL = os.environ.get("GUARDIAN_MODEL", "claude-sonnet-4-6")
JST = dt.timezone(dt.timedelta(hours=9))
NOW = dt.datetime.now(JST)
TODAY = NOW.date().isoformat()
UA = "Mozilla/5.0 (compatible; kusuri-compass-guardian/1.0; +https://www.kusuri-compass.com/about/)"

MAX_SEEN = 4000          # 見たリンクの控えの上限（古い順に捨てる）
MAX_AUDITED = 6000       # 調べた薬の控えの上限（一巡したら古い順にもう一度調べる）
MAX_LINK_CHECK = 250     # 1回に確かめるサイト内リンクの数


def log(*a) -> None:
    print("[guardian]", *a, file=sys.stderr, flush=True)


def save_out(name: str, data) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / name).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def load_out(name: str):
    try:
        return json.loads((OUT_DIR / name).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


# ───────────────────────── Claude ─────────────────────────

def call_claude(prompt: str, images: list[bytes] | None = None, max_tokens: int = 3000) -> str | None:
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        return None
    content: list[dict] = []
    for img in images or []:
        content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                     "data": base64.b64encode(img).decode()}})
    content.append({"type": "text", "text": prompt})
    try:
        r = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
            json={"model": MODEL, "max_tokens": max_tokens, "messages": [{"role": "user", "content": content}]},
            timeout=300,
        )
        r.raise_for_status()
        return "".join(b.get("text", "") for b in r.json().get("content", []) if b.get("type") == "text")
    except Exception as e:  # noqa: BLE001
        log("Claude 失敗:", e)
        return None


def parse_json_block(text: str | None):
    if not text:
        return None
    t = re.sub(r"```(?:json)?", "", text).strip()
    m = re.search(r"(\[.*\]|\{.*\})", t, re.S)
    try:
        return json.loads(m.group(1)) if m else None
    except json.JSONDecodeError:
        return None


# ═════════════════════════ 1) 制度ウォッチ ═════════════════════════

def fetch_html(url: str) -> str | None:
    try:
        r = requests.get(url, headers={"User-Agent": UA, "Accept-Language": "ja"}, timeout=40)
        if r.status_code != 200:
            log(f"{url} → HTTP {r.status_code}")
            return None
        if not r.encoding or r.encoding.lower() == "iso-8859-1":
            r.encoding = r.apparent_encoding
        return r.text
    except requests.RequestException as e:
        log(f"{url} を読めなかった: {e}")
        return None


def extract_page(html: str, base: str) -> dict:
    """ページ本文から「リンクの一覧」「更新日」「本文の文字」を取り出す"""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, "lxml")
    for t in soup(["script", "style", "noscript"]):
        t.decompose()
    main = soup.select_one("#content") or soup.select_one("main") or soup.select_one("#main") or soup.body or soup
    links, seen = [], set()
    for a in main.find_all("a", href=True):
        href = a["href"].strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        url = urllib.parse.urljoin(base, href)
        if url.split("#")[0] == base.split("#")[0]:
            continue                       # 同じページ内の目次リンク
        text = re.sub(r"\s+", " ", a.get_text(" ", strip=True))
        text = re.sub(r"\s*NEW\s*$", "", text)   # 新着の「NEW」印は数日で消えるので、同じお知らせとして扱う
        if not text or (url, text) in seen:
            continue
        seen.add((url, text))
        links.append({"text": text[:160], "url": url})
    text = re.sub(r"\s+", " ", main.get_text(" ", strip=True))
    m = re.search(r"更新日\s*[:：]?\s*([0-9０-９]{4}年\s*[0-9０-９]{1,2}月\s*[0-9０-９]{1,2}日)", text)
    updated = unicodedata.normalize("NFKC", m.group(1)).replace(" ", "") if m else ""
    return {"links": links, "updated": updated, "text": text}


def link_id(link: dict) -> str:
    return hashlib.sha1(f"{link['url']}|{link['text']}".encode()).hexdigest()[:12]


def site_facts() -> str:
    """サイトがいま前提にしている制度の事実（公式ページとの突き合わせ用）"""
    out = []
    try:
        ts = (ROOT / "lib" / "otc-similar-77.ts").read_text(encoding="utf-8")
        m = re.search(r"export const OTC_SIMILAR_META = \{(.*?)\n\} as const", ts, re.S)
        if m:
            out.append("■ lib/otc-similar-77.ts の OTC_SIMILAR_META（サイトの表示に使う値）\n" + m.group(1).strip())
        names = re.findall(r"\{ no: (\d+), name: '([^']+)'", ts)
        if names:
            out.append(f"■ lib/otc-similar-77.ts の対象成分 {len(names)}件\n" + "、".join(n for _, n in names))
    except OSError:
        pass
    try:
        d = json.loads((ROOT / "data" / "otc-similar-items.json").read_text(encoding="utf-8"))
        out.append("■ data/otc-similar-items.json（処方薬ページ・上乗せ額の元データ）\n"
                   f"作成 {d.get('generated_at')} ／ 品目数 {d.get('total')} ／ 元ファイル {d.get('source_files')}\n注記: {d.get('note')}")
    except (OSError, json.JSONDecodeError):
        pass
    try:
        py = (ROOT / "scraper" / "gen_column.py").read_text(encoding="utf-8")
        m = re.search(r'POLICY_CONTEXT = """(.*?)"""', py, re.S)
        if m:
            out.append("■ scraper/gen_column.py の POLICY_CONTEXT（コラム自動生成が使う事実。先頭部分）\n" + m.group(1).strip()[:1400])
    except OSError:
        pass
    try:
        d = json.loads((ROOT / "data" / "sns" / "policy.json").read_text(encoding="utf-8"))
        out.append("■ data/sns/policy.json（SNS自動投稿が使う事実）\n" + json.dumps(d.get("facts", d), ensure_ascii=False)[:1200])
    except (OSError, json.JSONDecodeError):
        pass
    return "\n\n".join(out)


WATCH_PROMPT = """あなたは日本の市販薬比較サイト「クスリノコンパス」の制度担当です。
厚生労働省のページに新しく出たお知らせと、制度ページの今の本文を渡します。
サイトの記述を直す必要があるものだけを選び、どこをどう直すかを書いてください。

サイトが扱うこと:
- OTC類似薬の「特別の料金」（一部保険外療養。サイトでは「上乗せ料金」と呼ぶ）: 開始日、対象成分・品目、料率、対象外になる人
- 薬価（薬価基準の改定・収載。上乗せ額の計算の元）
- 市販薬のリスク区分の変更、スイッチOTC（医療用から市販薬への転用）、要指導医薬品
- 市販薬の安全性情報（使用上の注意の改訂、回収）
扱わないこと（選ばない）: 人事、入札・公募、会議の開催案内だけのもの、統計、労働・年金・介護・感染症など薬と関係ない話題

サイトがいま前提にしている事実:
{facts}

{official}

新しく出たお知らせ（題名とURLだけ。中身は読めていない）:
{items}

返事は JSON の配列だけ（前後に文章を書かない）。直す必要がなければ [] 。
[{{"title": "何が起きたか（40字以内）", "url": "根拠のURL", "level": "要対応 または 参考",
   "what": "サイトの記述とどう食い違うか／何が変わったか（事実だけ、120字以内）",
   "fix": "サイトのどのファイル・どのページを、どう直すか（120字以内）"}}]

決まり:
- 「要対応」は、サイトに今のせている日付・数・対象・金額が事実と食い違う（または食い違うようになる）ものだけ
- 題名だけでは中身がわからないお知らせは「参考」にして、what に「題名からの推測」と書く
- 渡した文章にない事実を作らない。URLは渡したものをそのまま使う
- 最大8件。同じ話は1件にまとめる
"""


def watch(dry: bool) -> int:
    cfg = json.loads(SOURCES.read_text(encoding="utf-8"))
    keywords = cfg.get("keywords", [])
    state = store.get_json(STATE_KEY, {})
    wstate = state.setdefault("watch", {})
    result = {"date": TODAY, "sources": [], "findings": [], "new_items": [], "errors": []}
    new_items: list[dict] = []
    official_blocks: list[str] = []
    page_urls: set[str] = set()

    for src in cfg.get("sources", []):
        sid, url = src["id"], src["url"]
        html = fetch_html(url)
        if html is None:
            result["errors"].append(f"{src['name']} を読めなかった（{url}）")
            continue
        page = extract_page(html, url)
        prev = wstate.get(sid)
        seen = set((prev or {}).get("seen", []))
        fresh = [l for l in page["links"] if link_id(l) not in seen]
        first_run = prev is None
        changed_date = bool(prev) and page["updated"] and page["updated"] != prev.get("updated")

        picked: list[dict] = []
        if not first_run:
            if src.get("mode") == "news":
                picked = [l for l in fresh if any(k in l["text"] for k in keywords)]
            else:
                picked = fresh
        for l in picked:
            new_items.append({**l, "source": src["name"]})

        # 制度ページ: 初回・更新日が変わった・新しいリンクが出た とき、本文をサイトの記述と突き合わせる
        if src.get("factcheck") and (first_run or changed_date or picked):
            why = "初回の突き合わせ" if first_run else (f"更新日が {prev.get('updated')} → {page['updated']}" if changed_date else "新しいリンク")
            link_lines = "\n".join(f"- {l['text']}｜{l['url']}" for l in page["links"][:60])
            official_blocks.append(f"■ {src['name']}（{url}、更新日 {page['updated'] or '不明'}、{why}）\n{page['text'][:9000]}"
                                   f"\n\nこのページから張られているリンク:\n{link_lines}")
            page_urls.update(l["url"] for l in page["links"])

        result["sources"].append({"name": src["name"], "url": url, "links": len(page["links"]), "new": len(picked),
                                  "updated": page["updated"], "first_run": first_run})
        ids = list(dict.fromkeys(list((prev or {}).get("seen", [])) + [link_id(l) for l in page["links"]]))
        wstate[sid] = {"seen": ids[-MAX_SEEN:], "updated": page["updated"] or (prev or {}).get("updated", ""),
                       "checked": TODAY}

    result["new_items"] = new_items
    if new_items or official_blocks:
        items_txt = "\n".join(f"- {i['text']}｜{i['url']}（{i['source']}）" for i in new_items[:40]) or "（なし）"
        official = ("厚労省の制度ページの今の本文:\n" + "\n\n".join(official_blocks)) if official_blocks else "（制度ページは前回から変わっていない）"
        ans = parse_json_block(call_claude(WATCH_PROMPT.format(facts=site_facts(), official=official, items=items_txt)))
        if isinstance(ans, list):
            ok_urls = {i["url"] for i in new_items} | {s["url"] for s in cfg.get("sources", [])} | page_urls
            for f in ans[:8]:
                if not isinstance(f, dict) or not f.get("title"):
                    continue
                url = str(f.get("url", ""))
                # 根拠のURLは、渡したページか、そのページから張られているリンクだけ通す
                if url not in ok_urls:
                    url = next((s["url"] for s in cfg["sources"] if s.get("factcheck")), "")
                result["findings"].append({"title": str(f["title"])[:60], "url": url,
                                           "level": "要対応" if f.get("level") == "要対応" else "参考",
                                           "what": str(f.get("what", ""))[:200], "fix": str(f.get("fix", ""))[:200]})
        elif new_items:
            # Claude が使えないときは、見つけた題名をそのまま知らせる
            for i in new_items[:8]:
                result["findings"].append({"title": i["text"][:60], "url": i["url"], "level": "参考",
                                           "what": f"{i['source']}に新しく出たお知らせ（自動の判定なし）", "fix": "中身を読んで、サイトに関係するか確認する"})
            result["errors"].append("Claude で判定できなかったので、題名だけ知らせています")

    if not dry and not store.put_json(STATE_KEY, state):
        result["store_error"] = True
    save_out("watch.json", result)
    log(f"制度ウォッチ: {len(result['sources'])}ページ、新着 {len(new_items)}件、知らせる {len(result['findings'])}件")
    return 0


# ═════════════════════════ 2) データ監査 ═════════════════════════

MIN_EFFECT_LENGTH = 2
QUARANTINE_MIN_ID = 1_000_000
EFFECT_PLACEHOLDERS = {"不明", "未定", "未登録", "準備中", "情報準備中", "なし", "—", "－", "―", "-"}
RE_PMDA = re.compile(r"([A-Z]\d{10})_(\d+)_(\d+)\s*$")


def is_indexable(m: dict) -> bool:
    """lib/indexable.ts の isIndexableMedicine と同じ判定（検索に出している薬か）"""
    if isinstance(m.get("id"), int) and m["id"] >= QUARANTINE_MIN_ID and m.get("source") == "pmda":
        return False
    if not [i for i in (m.get("ings") or []) if isinstance(i, str) and i.strip()]:
        return False
    e = (m.get("effect") or "").strip()
    return len(e) >= MIN_EFFECT_LENGTH and e not in EFFECT_PLACEHOLDERS


def pmda_detail_url(m: dict) -> str | None:
    mm = RE_PMDA.search(m.get("pmda_url") or "")
    return f"https://www.info.pmda.go.jp/ogo/{mm.group(1)}_{mm.group(2)}_{mm.group(3)}" if mm else None


def norm_ing(s: str) -> str:
    """成分名だけにそろえる: 'イブプロフェン(450mg)' → 'イブプロフェン'"""
    s = unicodedata.normalize("NFKC", s or "")
    s = re.sub(r"\([^()]*\)\s*$", "", s)                 # 末尾の分量
    s = re.sub(r"[\[\]［］()（）\s・,，、]", "", s)
    s = re.sub(r"(日局|局外規|JP|水和物)$", "", s)
    return s.lower()


def norm_text(s: str) -> str:
    return re.sub(r"[\s、，,。．.・･]", "", unicodedata.normalize("NFKC", s or ""))


def compare_medicine(m: dict, parsed: dict, name_matches) -> list[dict]:
    """サイトの1品と PMDA のページを比べ、食い違いを返す"""
    out = []
    if not name_matches(m.get("name", ""), parsed.get("name", "")):
        return [{"kind": "name", "level": "重大", "detail": f"PMDA のページは別の製品「{parsed.get('name', '')[:40]}」"}]
    site = {norm_ing(i) for i in (m.get("ings") or []) if norm_ing(i)}
    page = {norm_ing(i) for i in (parsed.get("ings") or []) if norm_ing(i)}
    if page and site != page:
        only_site, only_page = sorted(site - page), sorted(page - site)
        level = "重大" if not (site & page) else "要確認"
        bits = []
        if only_site:
            bits.append("サイトだけにある: " + "、".join(only_site[:5]))
        if only_page:
            bits.append("添付文書だけにある: " + "、".join(only_page[:5]))
        out.append({"kind": "ings", "level": level, "detail": "成分が違う（" + "／".join(bits) + "）"})
    r_site, r_page = m.get("risk"), parsed.get("risk")
    label = {1: "第1類", 2: "第2類", 2.5: "指定第2類", 3: "第3類"}
    if r_page is not None:
        if r_site in label and float(r_site) != float(r_page):
            out.append({"kind": "risk", "level": "重大",
                        "detail": f"区分が違う（サイト {label[r_site]} ／ 添付文書 {label.get(r_page, r_page)}）"})
        elif r_site not in label:
            out.append({"kind": "risk_empty", "level": "埋められる", "detail": f"区分が未取得（添付文書は {label.get(r_page, r_page)}）"})
    e_site, e_page = norm_text(m.get("effect", "")), norm_text(parsed.get("effect", ""))
    if e_site and e_page and e_site != e_page:
        ratio = difflib.SequenceMatcher(None, e_site[:400], e_page[:400]).ratio()
        if ratio < 0.5 and e_site not in e_page and e_page not in e_site:
            out.append({"kind": "effect", "level": "要確認", "detail": f"効能・効果の文章が大きく違う（一致度 {ratio:.0%}）"})
    return out


def whole_data_counts(meds: list[dict]) -> dict:
    """全件の整合（通信なし）"""
    idx = [m for m in meds if is_indexable(m)]
    names: dict[str, int] = {}
    for m in idx:
        k = unicodedata.normalize("NFKC", m.get("name", "")) + "|" + (m.get("maker") or "")
        names[k] = names.get(k, 0) + 1
    return {
        "全件": len(meds),
        "検索に出している薬": len(idx),
        "成分が空（非公開）": sum(1 for m in meds if not (m.get("ings") or [])),
        "成分ずれの疑いで隔離中": sum(1 for m in meds if isinstance(m.get("id"), int) and m["id"] >= QUARANTINE_MIN_ID and m.get("source") == "pmda"),
        "検索に出ているのに区分が未取得": sum(1 for m in idx if m.get("risk") not in (1, 2, 2.5, 3)),
        "検索に出ているのにPMDAのリンクなし": sum(1 for m in idx if not pmda_detail_url(m)),
        "同じ名前・同じ会社の重複": sum(1 for v in names.values() if v > 1),
    }


def audit(sample: int, dry: bool) -> int:
    import pmda_backfill_v2 as PB   # 既存の取得・解析をそのまま使う（照合の規則を二重に持たない）

    meds = json.loads((ROOT / "data" / "medicines.json").read_text(encoding="utf-8"))["medicines"]
    state = store.get_json(STATE_KEY, {})
    astate = state.setdefault("audit", {})
    audited: list[int] = astate.get("audited", [])
    counts = whole_data_counts(meds)
    result = {"date": TODAY, "counts": counts, "prev_counts": astate.get("counts"), "prev_date": astate.get("date"),
              "checked": 0, "ok": 0, "problems": [], "gone": [], "fillable": 0, "unparsed": 0, "error": ""}

    pool = [m for m in meds if is_indexable(m) and pmda_detail_url(m)]
    done = set(audited)
    fresh = [m for m in pool if m["id"] not in done]
    if len(fresh) < sample:                 # 一巡した。古い順にもう一度
        audited = audited[len(audited) // 2:]
        done = set(audited)
        fresh = [m for m in pool if m["id"] not in done]
    rnd = random.Random(TODAY)
    targets = rnd.sample(fresh, min(sample, len(fresh)))

    fetcher = PB.Fetcher()
    errors_in_a_row = 0
    for i, m in enumerate(targets, 1):
        url = pmda_detail_url(m)
        kind, html, actual = fetcher.fetch_with_rev_fallback(url)
        if kind == PB.ERROR:
            errors_in_a_row += 1
            if errors_in_a_row >= PB.MAX_CONSECUTIVE_ERROR:
                result["error"] = f"PMDA に続けて {errors_in_a_row} 回つながらなかったので、{i - errors_in_a_row}品で打ち切りました"
                break
            continue
        errors_in_a_row = 0
        result["checked"] += 1
        audited.append(m["id"])
        if kind == PB.EMPTY:
            result["gone"].append({"id": m["id"], "name": m.get("name", ""), "pmda": url})
            continue
        parsed = PB.parse_detail(html)
        if not parsed.get("name") and not parsed.get("ings"):
            result["unparsed"] += 1
            continue
        diffs = compare_medicine(m, parsed, PB.name_matches)
        hard = [d for d in diffs if d["level"] in ("重大", "要確認")]
        result["fillable"] += sum(1 for d in diffs if d["level"] == "埋められる")
        if hard:
            result["problems"].append({"id": m["id"], "name": m.get("name", ""), "maker": m.get("maker", ""),
                                       "pmda": actual or url, "level": "重大" if any(d["level"] == "重大" for d in hard) else "要確認",
                                       "diffs": [d["detail"] for d in hard]})
        else:
            result["ok"] += 1
        if i % 25 == 0:
            log(f"データ監査 {i}/{len(targets)}")

    result["problems"].sort(key=lambda p: (p["level"] != "重大", p["name"]))
    if not dry:
        astate.update({"audited": audited[-MAX_AUDITED:], "counts": counts, "date": TODAY})
        if not store.put_json(STATE_KEY, state):
            result["store_error"] = True
    save_out("audit.json", result)
    log(f"データ監査: {result['checked']}品を突き合わせ、食い違い {len(result['problems'])}品、PMDAにページなし {len(result['gone'])}品")
    return 0


# ═════════════════════════ 3) 使いやすさ ═════════════════════════

READABILITY_JS = r"""
() => {
  const vis = (el) => {
    const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && parseFloat(s.opacity) > 0.05;
  };
  let total = 0, small = 0; const smallEx = [];
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (w.nextNode()) {
    const t = w.currentNode.nodeValue.replace(/\s+/g, ' ').trim();
    const el = w.currentNode.parentElement;
    if (!t || !el || el.closest('script,style,noscript,svg') || !vis(el)) continue;
    const fs = parseFloat(getComputedStyle(el).fontSize);
    total += t.length;
    if (fs < 14) { small += t.length; if (smallEx.length < 3 && t.length > 3) smallEx.push(`${Math.round(fs)}px「${t.slice(0, 18)}」`); }
  }
  let tiny = 0; const tinyEx = [];
  for (const el of document.querySelectorAll('a[href],button,select,input:not([type=hidden]),[role=button]')) {
    if (!vis(el)) continue;
    const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    if (el.tagName === 'A' && s.display === 'inline') continue;   // 文中のリンクは対象外
    if (r.height < 36 || r.width < 36) {
      tiny++;
      if (tinyEx.length < 3) tinyEx.push(`${Math.round(r.width)}×${Math.round(r.height)}px「${(el.innerText || el.getAttribute('aria-label') || el.tagName).trim().slice(0, 14)}」`);
    }
  }
  const links = [...new Set([...document.querySelectorAll('a[href]')].map((a) => a.href.split('#')[0])
    .filter((h) => h.startsWith(location.origin + '/')))];
  return { total, small, smallEx, tiny, tinyEx, links, h1: (document.querySelector('h1')?.innerText || '').trim().slice(0, 60) };
}
"""

UX_PROMPT = """あなたは高齢者向けの画面を見直す担当です。
日本の市販薬比較サイト「クスリノコンパス」のスマホ画面（幅390px、ページの上から約3画面ぶん）を{n}枚渡します。順番は次のとおりです。
{pages}

読む人は70代。老眼で、片手でスマホを持ち、薬の名前で検索して来ます。知りたいのは
「自分の薬と同じ成分の市販薬はあるか」「眠くなるか」「いくら増えるか」のどれかです。

この人が実際に迷う・読めない・押せない所を、影響の大きい順に最大5つ挙げてください。
- 画面に実際に見えていることだけを書く（見えていない部分を推測しない）
- 「全体的に」ではなく、どのページの、どの部分かを言う
- 直し方は1つに絞り、具体的に（例: 「〇〇の文字を16pxに」「ボタンを画面幅いっぱいに」「この箱を上から2番目に動かす」）
- 好みの話（色がきれいかどうか等）は書かない。問題が無ければ無理に挙げない

返事は JSON の配列だけ:
[{{"page": "ページのパス", "where": "どの部分か（30字以内）", "problem": "何に困るか（60字以内）", "fix": "直し方（60字以内）"}}]
"""


def ux(sample: int, base: str) -> int:
    import layout_patrol as LP
    from playwright.sync_api import sync_playwright

    base = base.rstrip("/")
    review_paths = ["/", "/switch/allegra/", "/otc-similar/", "/search/?q=%E9%A0%AD%E7%97%9B"]
    extra = LP.sitemap_sample(base, sample)
    med = next((p for p in extra if p.startswith("/medicines/") and p.count("/") == 3), None)
    if med:
        review_paths.insert(1, med)
    paths = list(dict.fromkeys(review_paths + LP.FIXED_PATHS + extra))
    shots_dir = OUT_DIR / "shots"
    shots_dir.mkdir(parents=True, exist_ok=True)
    result = {"date": TODAY, "pages": len(paths), "open_errors": [], "overflow": [], "small_text": [], "tiny_targets": [],
              "broken_links": [], "links_checked": 0, "review": [], "review_pages": [], "error": ""}
    link_from: dict[str, str] = {}
    shots: list[tuple[str, bytes]] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("CHROME_PATH") or None)
        ctx = browser.new_context(viewport={"width": LP.WIDTH, "height": LP.HEIGHT}, device_scale_factor=1,
                                  is_mobile=True, has_touch=True, locale="ja-JP",
                                  user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
                                             "(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1 kusuri-compass-guardian")
        page = ctx.new_page()
        for i, path in enumerate(paths, 1):
            try:
                resp = page.goto(base + path, wait_until="networkidle", timeout=60000)
                status = resp.status if resp else 0
                if status >= 400:
                    result["open_errors"].append({"path": path, "why": f"HTTP {status}"})
                    continue
                page.wait_for_timeout(400)
                over = page.evaluate(LP.FIND_OVERFLOW_JS)
                px = over["scrollWidth"] - over["clientWidth"]
                if px > 1:
                    result["overflow"].append({"path": path, "px": px, "what": [o["what"][:80] for o in over["offenders"][:2]]})
                r = page.evaluate(READABILITY_JS)
                if r["total"] > 200 and r["small"] / r["total"] > 0.15:
                    result["small_text"].append({"path": path, "share": round(r["small"] / r["total"], 2), "ex": r["smallEx"]})
                if r["tiny"] > 5:
                    result["tiny_targets"].append({"path": path, "n": r["tiny"], "ex": r["tinyEx"]})
                for h in r["links"]:
                    link_from.setdefault(h, path)
                if path in review_paths:
                    # ページの上から約3画面ぶんを1枚に（画面を縦に伸ばして撮り、元に戻す）
                    h = page.evaluate("Math.max(document.documentElement.scrollHeight, document.body.scrollHeight)")
                    page.set_viewport_size({"width": LP.WIDTH, "height": int(max(LP.HEIGHT, min(h, 2600)))})
                    page.wait_for_timeout(300)
                    img = page.screenshot(type="jpeg", quality=70)
                    page.set_viewport_size({"width": LP.WIDTH, "height": LP.HEIGHT})
                    shots.append((path, img))
                    name = re.sub(r"[^A-Za-z0-9_-]+", "_", path.strip("/"))[:60] or "top"
                    (shots_dir / f"{name}.jpg").write_bytes(img)
            except Exception as e:  # noqa: BLE001
                result["open_errors"].append({"path": path, "why": type(e).__name__})
            if i % 10 == 0:
                log(f"使いやすさ {i}/{len(paths)}")
        browser.close()

    # サイト内リンクが切れていないか（ページを開けたのに、そこから先が 404 になっていないか）
    urls = list(link_from)
    random.Random(TODAY).shuffle(urls)
    s = requests.Session()
    s.headers.update({"User-Agent": UA})
    for u in urls[:MAX_LINK_CHECK]:
        try:
            r = s.get(u, timeout=25, allow_redirects=True, stream=True)
            code = r.status_code
            r.close()
        except requests.RequestException as e:
            code = type(e).__name__
        result["links_checked"] += 1
        if not (isinstance(code, int) and code < 400):
            result["broken_links"].append({"url": u, "from": link_from[u], "status": code})
        time.sleep(0.15)

    # 代表ページの画面を見せて、迷う所を挙げさせる
    if shots:
        result["review_pages"] = [p for p, _ in shots]
        listing = "\n".join(f"{n}枚目: {p}" for n, (p, _) in enumerate(shots, 1))
        ans = parse_json_block(call_claude(UX_PROMPT.format(n=len(shots), pages=listing), images=[b for _, b in shots]))
        if isinstance(ans, list):
            for f in ans[:5]:
                if isinstance(f, dict) and f.get("problem"):
                    result["review"].append({k: str(f.get(k, ""))[:120] for k in ("page", "where", "problem", "fix")})
        else:
            result["error"] = "画面の見直し（Claude）は実行できませんでした"

    save_out("ux.json", result)
    log(f"使いやすさ: {len(paths)}ページ、リンク {result['links_checked']}本、切れ {len(result['broken_links'])}本、"
        f"はみ出し {len(result['overflow'])}、見直しの指摘 {len(result['review'])}件")
    return 0


# ═════════════════════════ 報告 ═════════════════════════

def search_link(name: str) -> str:
    return f"{SITE}/search/?q={urllib.parse.quote(name)}"


def render(kind: str) -> tuple[str, int]:
    """Issue の本文と、課題の数を返す"""
    w, a, u = load_out("watch.json"), (load_out("audit.json") if kind == "weekly" else None), (load_out("ux.json") if kind == "weekly" else None)
    issues: list[tuple[str, str]] = []      # (課題, 解決策)
    checked: list[str] = []

    if w:
        for f in w["findings"]:
            mark = "【要対応】" if f["level"] == "要対応" else "【参考】"
            issues.append((f"{mark}制度: {f['title']} — {f['what']}（[根拠]({f['url']})）", f["fix"]))
        news = sum(s["new"] for s in w["sources"])
        firsts = [s["name"] for s in w["sources"] if s["first_run"]]
        line = f"制度: 厚労省の {len(w['sources'])} ページを確認、新しいお知らせ {news}件"
        if firsts:
            line += "（初回なので、" + "・".join(firsts) + " は今ある内容を基準として覚えました）"
        checked.append(line)
        checked += [f"制度: {e}" for e in w["errors"]]

    if a:
        heavy = [p for p in a["problems"] if p["level"] == "重大"]
        light = [p for p in a["problems"] if p["level"] != "重大"]
        if heavy:
            rows = "".join(f"\n   - [{p['name']}]({search_link(p['name'])})（id {p['id']}）: " + "／".join(p["diffs"]) + f"（[添付文書]({p['pmda']})）"
                           for p in heavy[:40])
            # 2026-12-29: 以前は6品だけ載せ、残りは Artifacts の audit.json だった。Artifacts は司令塔から開けず
            #   直せなかったので、Issue に40品まで載せる
            more = f"\n   - ほか {len(heavy) - 40}品（全件は Actions の Artifacts の audit.json）" if len(heavy) > 40 else ""
            issues.append((f"【要対応】データ: 調べた {a['checked']}品のうち {len(heavy)}品が、添付文書と製品・成分・区分のどれかで食い違う{rows}{more}",
                           "食い違う薬を `data/medicines-overrides.json` で添付文書の値に直す。添付文書が別の製品のページだった薬は、成分・効能を空にして検索から外す"))
        if light:
            names = "、".join(f"[{p['name']}]({p['pmda']})" for p in light[:6])
            issues.append((f"【参考】データ: 表記の違いかもしれない食い違い {len(light)}品（{names}{' ほか' if len(light) > 6 else ''}）",
                           "添付文書を開いて、成分の言い換え（塩の違い・別名）か、本当に違うのかを見る"))
        if a["checked"] and len(a["gone"]) / a["checked"] > 0.1:
            issues.append((f"【参考】データ: 調べた {a['checked']}品のうち {len(a['gone'])}品は PMDA に添付文書のページが無い（販売終了か、URLの版ずれ）",
                           "`scraper/pmda_backfill_v2.py` の recheck で取り直す"))
        if a["prev_counts"]:
            for k, v in a["counts"].items():
                pv = a["prev_counts"].get(k)
                if isinstance(pv, int) and k != "全件" and abs(v - pv) >= max(20, pv * 0.03):
                    issues.append((f"【参考】データ: 「{k}」が {pv:,} → {v:,}（{a['prev_date']} から）", "意図した変更か確認する（取り込み・書き出しの直後なら問題なし）"))
        c = a["counts"]
        checked.append(f"データ: 検索に出している {c['検索に出している薬']:,}品のうち {a['checked']}品を PMDA の添付文書と突き合わせ"
                       f"（一致 {a['ok']}、食い違い {len(a['problems'])}、ページなし {len(a['gone'])}、読み取れず {a['unparsed']}）")
        checked.append(f"データ: 区分が未取得のまま検索に出ている薬 {c['検索に出ているのに区分が未取得']:,}品、隔離中 {c['成分ずれの疑いで隔離中']:,}品、成分が空 {c['成分が空（非公開）']:,}品")
        if a["fillable"]:
            checked.append(f"データ: 調べた中で、添付文書から区分を埋められる薬が {a['fillable']}品ありました")
        if a["error"]:
            checked.append("データ: " + a["error"])

    if u:
        if u["broken_links"]:
            by: dict[str, list[str]] = {}
            for b in u["broken_links"]:
                by.setdefault(b["from"], []).append(f"{b['url'].replace(SITE, '')}（{b['status']}）")
            ex = "；".join(f"{src} → {', '.join(v[:3])}" for src, v in list(by.items())[:4])
            issues.append((f"【要対応】使いやすさ: 切れているサイト内リンク {len(u['broken_links'])}本（{ex}）",
                           "リンクを作っている部品のURLの組み立てを直す（同じ形のリンクがまとめて切れているはず）"))
        for o in u["overflow"][:4]:
            issues.append((f"【要対応】使いやすさ: {SITE}{o['path']} がスマホで横に {o['px']}px はみ出す", "原因の候補: " + " ／ ".join(f"`{x}`" for x in o["what"]) + " に幅の上限か折り返しを付ける"))
        for e in u["open_errors"][:4]:
            issues.append((f"【要対応】使いやすさ: {SITE}{e['path']} が開けない（{e['why']}）", "Vercel のログでこのページのエラーを確認する"))
        for r in u["review"]:
            issues.append((f"【参考】使いやすさ: {r['page']} の「{r['where']}」— {r['problem']}", r["fix"]))
        if u["small_text"]:
            ex = "、".join(f"{s['path']}（{int(s['share'] * 100)}%）" for s in u["small_text"][:4])
            issues.append((f"【参考】使いやすさ: 14px未満の文字が多いページ {len(u['small_text'])}件（{ex}）", "注記・出典以外の本文は16px以上にする"))
        if u["tiny_targets"]:
            ex = "、".join(f"{s['path']}（{s['n']}個、例 {s['ex'][0] if s['ex'] else ''}）" for s in u["tiny_targets"][:3])
            issues.append((f"【参考】使いやすさ: 押しにくい小さなボタン・リンクが多いページ {len(u['tiny_targets'])}件（{ex}）", "高さ・幅を44px以上にする"))
        checked.append(f"使いやすさ: スマホ幅で {u['pages']}ページを開き、サイト内リンク {u['links_checked']}本を確認。"
                       f"画面を見直したページ: {'、'.join(u['review_pages']) or 'なし'}")
        if u["error"]:
            checked.append("使いやすさ: " + u["error"])

    if (w and w.get("store_error")) or (a and a.get("store_error")):
        issues.append(("【要対応】見張り: 覚え書き（どのお知らせを見たか）を保存できなかった。このままだと新しいお知らせを見分けられない",
                       "Secrets の SUPABASE_URL と SUPABASE_SERVICE_KEY（service_role の鍵）を確認する"))
    issues.sort(key=lambda x: not x[0].startswith("【要対応】"))
    lines = ["## 今ある課題", ""]
    lines += [f"{n}. {t}" for n, (t, _) in enumerate(issues, 1)] or ["見つかりませんでした。"]
    lines += ["", "## 解決策", ""]
    lines += [f"{n}. {fix}" for n, (_, fix) in enumerate(issues, 1)] or ["なし。"]
    lines += ["", "## 確認したこと", ""] + [f"- {c}" for c in checked]
    lines += ["", "---", "見張りエージェント（`agent/guardian.py`）。サイトは書き換えていません。直すときは、この Issue の番号を Claude に伝えてください。"]
    return "\n".join(lines) + "\n", len(issues)


def report(kind: str, post: bool) -> int:
    body, n = render(kind)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "report.md").write_text(body, encoding="utf-8")
    print(body)
    if not post:
        return 0
    if kind == "daily" and n == 0:
        log("制度に動きなし。Issue は立てません")
        return 0
    token, repo = os.environ.get("GITHUB_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    if not token or not repo:
        log("GITHUB_TOKEN / GITHUB_REPOSITORY がないので Issue は作りません")
        return 0
    h = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    requests.post(f"https://api.github.com/repos/{repo}/labels", headers=h, timeout=30,
                  json={"name": "guardian", "color": "b42318", "description": "見張りエージェント（制度・データ・使いやすさ）"})
    urgent = "【要対応】" in body
    title = (f"制度に動き {TODAY}（見張りエージェント）" if kind == "daily" else f"週次の点検 {TODAY}（見張りエージェント・課題 {n}件）")
    owner = repo.split("/")[0]
    if urgent:
        body = f"@{owner} 要対応が含まれます。\n\n" + body
    r = requests.post(f"https://api.github.com/repos/{repo}/issues", headers=h, timeout=30,
                      json={"title": title, "body": body, "labels": ["guardian"]})
    log("Issue:", r.status_code, r.json().get("html_url", ""))
    return 0 if r.ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("watch"); p.add_argument("--dry", action="store_true")
    p = sub.add_parser("audit"); p.add_argument("--sample", type=int, default=150); p.add_argument("--dry", action="store_true")
    p = sub.add_parser("ux"); p.add_argument("--sample", type=int, default=18); p.add_argument("--base", default=SITE)
    p = sub.add_parser("report"); p.add_argument("--kind", choices=["daily", "weekly"], required=True); p.add_argument("--no-post", action="store_true")
    a = ap.parse_args()
    if a.cmd == "watch":
        return watch(a.dry)
    if a.cmd == "audit":
        return audit(a.sample, a.dry)
    if a.cmd == "ux":
        return ux(a.sample, a.base)
    return report(a.kind, not a.no_post)


if __name__ == "__main__":
    sys.exit(main())
