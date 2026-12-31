#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
pmda_backfill_v2.py -- PMDA 詳細ページから ings / effect を埋める

v1 からの変更:
  1. 空応答（HTTP 200 で本文なし）をブロックと誤認しないようにした。
     死んだレコードが連続するのは正常な状況であり、中断すべきではない。
     中断するのは通信エラー（403/429/タイムアウト等）が連続したときだけ。
  2. backfill_attempts カラムで試行回数を記録し、繰り返し失敗するレコードを
     自動的に対象から外す。同じ場所で止まり続ける問題を解消。
  3. 成分テーブルを持たない製品（綿棒・検査キット等）も自然に迂回される。

事前に必要なSQL:
    alter table medicines
      add column if not exists backfill_attempts integer not null default 0;

使い方:
    python pmda_backfill_v2.py --sample 20          # 読むだけ
    python pmda_backfill_v2.py --run --limit 1000   # 書き込み

2026-11 追加（成分ずれの修理）:
  8月の取り込み分（id 1,000,000 以上・source "pmda"、約3,200品）で、成分・効能が別の製品のものに
  なっていた。原因は「取ったページが本当にその製品のページか」を確かめずに書いていたこと
  （rev を前後にずらして開いたページや、販売終了で別の文書が返ったページをそのまま採用していた）。
    1. 書き込む前に、ページの製品名とレコードの名前が合っているかを必ず確かめる。合わなければ書かない
    2. --recheck で、すでに書いてしまった約3,200品を開き直して確かめる
         名前が合う    → 成分・効能・区分・メーカーをページの内容で上書きし、source を "pmda_refetch" に
         合わない/消えた → 成分・効能を空にし、source を "pmda_mismatch" に（空なのでページは自動で noindex）
         名前が読めない → 何もしない（件数だけ報告）
       source が変わったものは対象から外れるので、何回に分けて流しても続きから進む。
    python pmda_backfill_v2.py --recheck --sample 30           # 確かめるだけ（書かない）
    python pmda_backfill_v2.py --recheck --run --limit 1000    # 修理を書き込む
"""

import argparse
import json
import os
import re
import sys
import time
import unicodedata

import requests
from bs4 import BeautifulSoup

SCRIPT_VERSION = "pmda_backfill_v2.1"
QUARANTINE_MIN_ID = 1_000_000

UA = ("Mozilla/5.0 (compatible; kusuri-compass-bot/1.0; "
      "+https://kusuri-compass.com)")
SLEEP = 1.5
RETRY = 3
TIMEOUT = 40
EMPTY_THRESHOLD = 100          # これ未満のバイト数は空応答とみなす
MAX_CONSECUTIVE_ERROR = 5      # 通信エラーがこれだけ続いたら中断
MAX_ATTEMPTS = 2               # この回数を超えたレコードは以後対象外

REPAIRED_SOURCES = ("pmda_refetch", "pmda_mismatch")
SITE_JSON = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "medicines.json")


def site_ings_by_id():
    """サイトのデータ（data/medicines.json）の成分を id ごとに返す（確かめるときの見比べ用）"""
    with open(SITE_JSON, encoding="utf-8") as f:
        meds = json.load(f)
    if isinstance(meds, dict):
        meds = meds.get("medicines", [])
    return {str(m.get("id")): {"name": m.get("name"), "ings": m.get("ings") or []} for m in meds}


def quarantined_ids():
    """サイトのデータで隔離（検索に出さない）になっている薬の id を小さい順に返す"""
    with open(SITE_JSON, encoding="utf-8") as f:
        meds = json.load(f)
    if isinstance(meds, dict):
        meds = meds.get("medicines", [])
    ids = []
    for m in meds:
        try:
            i = int(m.get("id"))
        except (TypeError, ValueError):
            continue
        if i >= QUARANTINE_MIN_ID and m.get("source") == "pmda":
            ids.append(i)
    return sorted(ids)


RE_DETAIL = re.compile(r"/ogo/([A-Z]\d{10})_(\d+)_(\d+)\s*$")

SKIP_ING_LABELS = {"添加物", "成分", "分量", "内訳", "成分分量", ""}

# 取得結果の種別
OK, EMPTY, ERROR = "ok", "empty", "error"


# ------------------------------------------------------------------ 名前の照合

_NAME_NOTE = re.compile(r"[(（\[［〈《＜<【〔][^)）\]］〉》＞>】〕]*[)）\]］〉》＞>】〕]")
_NAME_DROP = re.compile(r"[\s「」『』\"'“”‘’・･｢｣]")
_NAME_SPLIT = re.compile(r"[、,，/／|｜]|又は|または")


def norm_name(s):
    """全角半角をそろえ、括弧の付記（（ポンプ）など）と記号・空白を外す"""
    s = unicodedata.normalize("NFKC", s or "")
    s = _NAME_NOTE.sub("", s)
    return _NAME_DROP.sub("", s).lower()


def name_matches(row_name, page_name):
    """レコードの名前とページの製品名が同じ製品か。
    ページに販売名が複数並ぶことがあるので、区切って1つずつ完全一致で比べる。
    「ルグナン錠EXα」と「ルグナン錠EXαプレミアム」のような兄弟製品を同じとみなさないよう、部分一致は使わない"""
    a = norm_name(row_name)
    if not a:
        return False
    cands = [page_name or ""] + _NAME_SPLIT.split(page_name or "")
    return any(a == norm_name(c) for c in cands if c)


# ------------------------------------------------------------------ 整形

def clean(s):
    if s is None:
        return ""
    s = s.replace("\u3000", " ")
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def to_half_paren(s):
    return s.replace("（", "(").replace("）", ")")


def format_ingredient(name, amount):
    """
    既存データの形式に合わせる: 'イブプロフェン(450mg)'

    成分名自体が括弧を含むことがある（例: アミノエチルスルホン酸(タウリン)）。
    そのまま連結すると page.tsx の amountOf() が最初の括弧を分量と誤認するため、
    成分名側の括弧は角括弧に置き換え、丸括弧は分量専用にする。
    """
    name = clean(name)
    for a, b in (("（", "［"), ("）", "］"), ("(", "［"), (")", "］")):
        name = name.replace(a, b)
    amount = to_half_paren(clean(amount))
    if not name:
        return None
    if not amount:
        return name
    return f"{name}({amount})"


# ------------------------------------------------------------------ 解析

def build_label_map(soup):
    out = {}
    for row in soup.find_all("tr"):
        tds = row.find_all("td")
        if len(tds) < 2:
            continue
        label = clean(tds[0].get_text(" ", strip=True))
        value = clean(tds[1].get_text(" ", strip=True))
        if label and label not in out:
            out[label] = value
    return out


def find_ingredient_table(soup):
    for table in soup.find_all("table"):
        first = table.find("tr")
        if not first:
            continue
        ths = [clean(c.get_text(" ", strip=True)) for c in first.find_all("th")]
        if len(ths) >= 2 and ths[0] == "成分" and ths[1] == "分量":
            return table
    return None


def parse_ingredients(soup):
    table = find_ingredient_table(soup)
    if table is None:
        return []
    out = []
    for row in table.find_all("tr"):
        tds = row.find_all("td")
        if not tds:
            continue
        name = clean(tds[0].get_text(" ", strip=True))
        if name in SKIP_ING_LABELS:
            continue
        amount = clean(tds[1].get_text(" ", strip=True)) if len(tds) > 1 else ""
        item = format_ingredient(name, amount)
        if item and item not in out:
            out.append(item)
    return out


RISK_MAP = {
    "第１類医薬品": 1, "第1類医薬品": 1,
    "第２類医薬品": 2, "第2類医薬品": 2,
    "第「２」類医薬品": 2.5, "第「2」類医薬品": 2.5, "指定第２類医薬品": 2.5,
    "第３類医薬品": 3, "第3類医薬品": 3,
}


def parse_detail(html):
    soup = BeautifulSoup(html, "lxml")
    lm = build_label_map(soup)
    risk_label = clean(lm.get("リスク区分等", ""))
    return {
        "ings": parse_ingredients(soup),
        "effect": clean(lm.get("効能・効果", "")),
        "maker": clean(lm.get("製造販売会社", "")),
        "risk_label": risk_label,
        "risk": RISK_MAP.get(risk_label.replace(" ", "")),
        "name": page_name(soup, lm),
    }


def page_name(soup, lm):
    for k in ("製品名", "販売名", "一般用医薬品の販売名", "商品名", "名称"):
        if clean(lm.get(k, "")):
            return clean(lm.get(k, ""))
    t = soup.find("title")
    return clean(t.get_text(" ", strip=True)) if t else ""


# ------------------------------------------------------------------ 取得

class Fetcher:
    def __init__(self):
        self.s = requests.Session()
        self.s.headers.update({
            "User-Agent": UA,
            "Accept-Language": "ja,en;q=0.8",
        })
        self.requests_made = 0

    def get_html(self, url):
        """
        戻り値 (種別, html)
          OK    : 本文が取れた
          EMPTY : HTTP 200 だが本文が空、または 404。レコード側の問題
          ERROR : 通信エラー・403・429 等。こちらだけがブロックの兆候
        """
        for attempt in range(RETRY):
            try:
                r = self.s.get(url, timeout=TIMEOUT, allow_redirects=True)
                self.requests_made += 1
                time.sleep(SLEEP)

                if r.status_code in (403, 429, 503):
                    print(f"    HTTP {r.status_code}", file=sys.stderr)
                    return ERROR, None
                if r.status_code == 404:
                    return EMPTY, None
                if r.status_code != 200:
                    return ERROR, None
                if len(r.content) < EMPTY_THRESHOLD:
                    return EMPTY, None
                return OK, r.content.decode("euc-jp", errors="replace")

            except Exception as e:
                print(f"    retry {attempt+1}/{RETRY}: {e}", file=sys.stderr)
                time.sleep(SLEEP * (attempt + 2) * 2)
        return ERROR, None

    def fetch_with_rev_fallback(self, detail_url):
        """rev のずれを前後に探る。戻り値 (種別, html, 成功したURL)"""
        kind, html = self.get_html(detail_url)
        if kind == OK:
            return OK, html, detail_url
        if kind == ERROR:
            return ERROR, None, None

        m = RE_DETAIL.search(detail_url)
        if not m:
            return EMPTY, None, None
        pid, rev, seq = m.group(1), int(m.group(2)), m.group(3)

        for cand in (rev + 1, rev - 1, rev + 2):
            if cand < 1 or cand > 99:
                continue
            alt = f"https://www.info.pmda.go.jp/ogo/{pid}_{cand:02d}_{seq}"
            kind, html = self.get_html(alt)
            if kind == OK:
                return OK, html, alt
            if kind == ERROR:
                return ERROR, None, None
        return EMPTY, None, None


# ------------------------------------------------------------------ Supabase

class Supa:
    def __init__(self):
        self.url = (os.environ.get("SUPABASE_URL")
                    or os.environ.get("NEXT_PUBLIC_SUPABASE_URL", "")).rstrip("/")
        self.key = os.environ.get("SUPABASE_SERVICE_KEY", "")
        if not self.url or not self.key:
            sys.exit("ERROR: SUPABASE_URL と SUPABASE_SERVICE_KEY が必要です")
        self.h = {
            "apikey": self.key,
            "Authorization": f"Bearer {self.key}",
            "Content-Type": "application/json",
        }

    def fetch_targets(self, limit):
        params = {
            "select": ("id,name,detail_url,rev,effect,maker,risk,"
                       "risk_label,backfill_attempts"),
            "ings": "eq.[]",
            "detail_url": "not.is.null",
            "backfill_attempts": f"lt.{MAX_ATTEMPTS}",
            "order": "id.asc",
            "limit": str(limit),
        }
        r = requests.get(f"{self.url}/rest/v1/medicines",
                         headers=self.h, params=params, timeout=60)
        r.raise_for_status()
        return r.json()

    def fetch_by_ids(self, ids, select):
        """id の一覧で行を取る（150件ずつ）"""
        out = []
        for i in range(0, len(ids), 150):
            chunk = ids[i:i + 150]
            r = requests.get(f"{self.url}/rest/v1/medicines", headers=self.h, timeout=60,
                             params={"select": select, "id": "in.(" + ",".join(str(x) for x in chunk) + ")",
                                     "order": "id.asc"})
            r.raise_for_status()
            out.extend(r.json())
        return out

    def fetch_recheck_targets(self, limit):
        """成分ずれの疑いがある取り込み分。
        2026-12-27 変更: 対象は「サイトが検索に出していない薬」＝ data/medicines.json で
        id 1,000,000 以上・source "pmda" の薬（lib/indexable.ts の隔離と同じ条件）。
        以前は Supabase の source が "pmda" の行を探していたが、Supabase 側にその値の行は
        1件も無く（recheck-count で確認）、対象が 0 件になっていた。
        直した行は Supabase の source が pmda_refetch / pmda_mismatch になるので、次回は対象から外れる。"""
        ids = quarantined_ids()
        out = []
        for i in range(0, len(ids), 150):
            rows = self.fetch_by_ids(ids[i:i + 150],
                                     "id,name,detail_url,rev,effect,maker,risk,risk_label,ings,source")
            for x in rows:
                if x.get("detail_url") and x.get("ings") and x.get("source") not in REPAIRED_SOURCES:
                    out.append(x)
                    if len(out) >= limit:
                        return out
        return out

    def count(self, **filters):
        """条件に合う行数だけを数える（読むだけ）"""
        r = requests.get(f"{self.url}/rest/v1/medicines",
                         headers={**self.h, "Prefer": "count=exact", "Range": "0-0"},
                         params={"select": "id", **filters}, timeout=60)
        if r.status_code not in (200, 206):
            return f"読めず（{r.status_code}: {r.text[:120]}）"
        return int(r.headers.get("Content-Range", "*/0").split("/")[-1] or 0)

    def patch(self, row_id, payload):
        r = requests.patch(
            f"{self.url}/rest/v1/medicines?id=eq.{row_id}",
            headers={**self.h, "Prefer": "return=minimal"},
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            timeout=60,
        )
        if r.status_code not in (200, 204):
            raise RuntimeError(f"PATCH {row_id} 失敗 {r.status_code}: {r.text[:200]}")

    def bump_attempts(self, row):
        self.patch(row["id"],
                   {"backfill_attempts": (row.get("backfill_attempts") or 0) + 1})


def build_payload(row, parsed, actual_url):
    """空のフィールドにだけ書く。既存の値は絶対に触らない"""
    p = {}
    if parsed["ings"]:
        p["ings"] = parsed["ings"]
    if parsed["effect"] and not clean(row.get("effect")):
        p["effect"] = parsed["effect"]
    if parsed["maker"] and not clean(row.get("maker")):
        p["maker"] = parsed["maker"]
    if parsed["risk_label"] and not clean(row.get("risk_label")):
        p["risk_label"] = parsed["risk_label"]
    if parsed["risk"] is not None and row.get("risk") in (None, 0):
        p["risk"] = parsed["risk"]
    if actual_url and actual_url != row.get("detail_url"):
        m = RE_DETAIL.search(actual_url)
        if m:
            p["detail_url"] = actual_url
            p["rev"] = m.group(2)
    return p


# ------------------------------------------------------------------ main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", type=int, metavar="N",
                    help="N件を取得して結果を表示するだけ（書き込みなし）")
    ap.add_argument("--run", action="store_true", help="実際に書き込む")
    ap.add_argument("--limit", type=int, default=1000, help="--run 時の処理件数")
    ap.add_argument("--recheck", action="store_true",
                    help="成分ずれの疑いがある取り込み分を開き直して確かめる（2026-11）")
    ap.add_argument("--recheck-count", action="store_true",
                    help="取り直しの対象が何件あるかを条件ごとに数える（読むだけ）")
    ap.add_argument("--recheck-names", action="store_true",
                    help="サイトと Supabase で同じ id の名前がどう違うかを調べる（読むだけ）")
    args = ap.parse_args()

    if args.recheck_names:
        recheck_names()
        return
    if args.recheck_count:
        recheck_count()
        return
    if args.recheck:
        if not args.sample and not args.run:
            sys.exit("--recheck には --sample N か --run を付けてください")
        recheck(args.sample if args.sample else args.limit, bool(args.run))
        return

    if not args.sample and not args.run:
        sys.exit("--sample N か --run のどちらかを指定してください")

    limit = args.sample if args.sample else args.limit
    write = bool(args.run)

    supa = Supa()
    fet = Fetcher()

    rows = supa.fetch_targets(limit)
    print(f"[{SCRIPT_VERSION}] 対象 {len(rows)} 件 / "
          f"モード: {'書き込み' if write else 'サンプル（読み取りのみ）'}\n")

    if not rows:
        print("対象が0件でした。すべて処理済みか、フィルタ条件を確認してください。")
        return

    ok = no_data = dead = errors = 0
    consecutive_error = 0
    aborted = False
    lines = []

    for i, row in enumerate(rows, 1):
        name = row.get("name") or f"id={row['id']}"
        kind, html, actual = fet.fetch_with_rev_fallback(row["detail_url"])

        # --- 通信エラー: ブロックの兆候。連続したら中断する
        if kind == ERROR:
            errors += 1
            consecutive_error += 1
            print(f"[{i}/{len(rows)}] ! {name} — 通信エラー")
            if consecutive_error >= MAX_CONSECUTIVE_ERROR:
                print(f"\n!! 通信エラーが {MAX_CONSECUTIVE_ERROR} 件連続。"
                      f"ブロックの可能性があるため中断します。")
                aborted = True
                break
            continue

        consecutive_error = 0

        # --- 空応答: このレコードの実体がない。次へ進む
        if kind == EMPTY:
            dead += 1
            print(f"[{i}/{len(rows)}] × {name} — 実体なし")
            if write:
                try:
                    supa.bump_attempts(row)
                except Exception as e:
                    print(f"    カウンタ更新失敗: {e}", file=sys.stderr)
            continue

        parsed = parse_detail(html)

        # --- 別の製品のページだった（rev違い・販売終了で別の文書が返る など）。書かない
        if not name_matches(row.get("name"), parsed["name"]):
            no_data += 1
            print(f"[{i}/{len(rows)}] ≠ {name} — ページの製品名が違う（{parsed['name'][:30] or '読めない'}）")
            if write:
                try:
                    supa.bump_attempts(row)
                except Exception as e:
                    print(f"    カウンタ更新失敗: {e}", file=sys.stderr)
            continue

        payload = build_payload(row, parsed, actual)

        # --- 成分が取れなかった（綿棒・検査キット等）
        if not parsed["ings"]:
            no_data += 1
            print(f"[{i}/{len(rows)}] △ {name} — 成分テーブルなし")
            if write:
                try:
                    if payload:
                        supa.patch(row["id"], payload)   # 効能だけでも保存する
                    supa.bump_attempts(row)
                except Exception as e:
                    print(f"    書き込み失敗: {e}", file=sys.stderr)
            continue

        mark = "→" if actual == row["detail_url"] else "→(rev修正)"
        print(f"[{i}/{len(rows)}] ○ {name} {mark} "
              f"成分{len(parsed['ings'])}件 / 効能{len(parsed['effect'])}字")

        if len(lines) < 10:
            lines.append(
                f"- **{name}** — 成分: `{', '.join(parsed['ings'][:4])}"
                f"{'...' if len(parsed['ings']) > 4 else ''}`")

        if write:
            try:
                supa.patch(row["id"], payload)
                ok += 1
            except Exception as e:
                errors += 1
                print(f"    書き込み失敗: {e}", file=sys.stderr)
        else:
            ok += 1

    print("\n" + "=" * 60)
    print(f"成功 {ok} / 成分なし {no_data} / 実体なし {dead} / エラー {errors}")
    print(f"リクエスト {fet.requests_made} 回")
    if aborted:
        print("※ 通信エラー連続により中断しました")
    print("=" * 60)

    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(f"## PMDA バックフィル "
                    f"({'書き込み' if write else 'サンプル'})\n\n")
            f.write(f"- 対象: {len(rows)} 件\n")
            f.write(f"- 成功: **{ok}**\n")
            f.write(f"- 成分テーブルなし: {no_data}（綿棒・検査キット等）\n")
            f.write(f"- 実体なし: {dead}（販売中止・rev不明）\n")
            f.write(f"- 通信エラー: {errors}\n")
            f.write(f"- リクエスト: {fet.requests_made} 回\n")
            if aborted:
                f.write("\n> **通信エラー連続により中断しました。**"
                        "時間を空けて再実行してください。\n")
            if lines:
                f.write("\n### 取得例\n\n" + "\n".join(lines) + "\n")


# ------------------------------------------------------------------ recheck（成分ずれの修理）

def recheck_count():
    """取り直しの対象が Supabase に何件あるかを、条件ごとに数える（読むだけ・何も書かない）。
    2026-12-27 追加: recheck-sample が「対象 0 件」になった原因を調べるため。"""
    supa = Supa()
    big = f"gte.{QUARANTINE_MIN_ID}"
    rows = [
        ("medicines の全件", {}),
        (f"id {QUARANTINE_MIN_ID:,} 以上", {"id": big}),
        ("  うち source が pmda", {"id": big, "source": "eq.pmda"}),
        ("  うち source が pmda かつ detail_url あり", {"id": big, "source": "eq.pmda", "detail_url": "not.is.null"}),
        ("  うち source が pmda かつ detail_url あり かつ 成分が空でない",
         {"id": big, "source": "eq.pmda", "detail_url": "not.is.null", "ings": "neq.[]"}),
        ("  うち source が空（null）", {"id": big, "source": "is.null"}),
        ("  うち source が pmda_refetch", {"id": big, "source": "eq.pmda_refetch"}),
        ("  うち source が pmda_mismatch", {"id": big, "source": "eq.pmda_mismatch"}),
        ("source が pmda（id を問わず）", {"source": "eq.pmda"}),
        ("detail_url あり（id を問わず）", {"detail_url": "not.is.null"}),
    ]
    lines = ["## 取り直しの対象の数（読むだけ）", "", "| 条件 | 件数 |", "|---|---|"]
    for label, f in rows:
        n = supa.count(**f)
        print(f"{label}: {n}")
        lines.append(f"| {label.strip()} | {n} |")

    # サイトで隔離している薬が、Supabase にどう入っているか
    ids = quarantined_ids()
    got = supa.fetch_by_ids(ids, "id,detail_url,ings,source")
    tally = {}
    for x in got:
        k = str(x.get("source"))
        tally[k] = tally.get(k, 0) + 1
    extra = [
        ("サイトで隔離している薬（data/medicines.json）", len(ids)),
        ("  うち Supabase に同じ id がある", len(got)),
        ("  うち detail_url あり", sum(1 for x in got if x.get("detail_url"))),
        ("  うち detail_url あり かつ 成分が空でない かつ 未修理（＝取り直しの対象）",
         sum(1 for x in got if x.get("detail_url") and x.get("ings")
             and x.get("source") not in REPAIRED_SOURCES)),
    ] + [(f"  Supabase の source が {k}", v) for k, v in sorted(tally.items(), key=lambda kv: -kv[1])]
    for label, n in extra:
        print(f"{label}: {n}")
        lines.append(f"| {label.strip()} | {n} |")
    out = os.environ.get("GITHUB_STEP_SUMMARY")
    if out:
        with open(out, "a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")


def recheck_names():
    """サイト（data/medicines.json）と Supabase で、同じ id の薬の名前がどう違うかを調べる（読むだけ）。
    2026-12-27 追加: 隔離している薬は「成分は合っているが名前が別の薬」になっていると分かったため。
    結果は Step Summary と /tmp/recheck-names.csv に出す。何も書かない。PMDA にもアクセスしない。
    2026-12-31 追加: 隔離していない薬（検索に出ている薬）で名前が違うものは、全件をログと Step Summary、
    /tmp/recheck-names-live.csv に出す。"""
    import csv
    from collections import Counter

    def norm(s):
        return re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(s or "")))

    with open(SITE_JSON, encoding="utf-8") as f:
        meds = json.load(f)
    if isinstance(meds, dict):
        meds = meds.get("medicines", [])
    site = {}
    for m in meds:
        try:
            site[int(m.get("id"))] = m
        except (TypeError, ValueError):
            pass
    q_ids = set(quarantined_ids())

    supa = Supa()
    rows, start = [], 0
    while True:
        r = requests.get(f"{supa.url}/rest/v1/medicines", timeout=60,
                         headers={**supa.h, "Range-Unit": "items", "Range": f"{start}-{start + 999}"},
                         params={"select": "id,name,maker,detail_url,source", "order": "id.asc"})
        r.raise_for_status()
        part = r.json()
        rows.extend(part)
        if len(part) < 1000:
            break
        start += 1000
    sb = {int(x["id"]): x for x in rows}

    site_name_to_ids = {}
    for i, m in site.items():
        site_name_to_ids.setdefault(norm(m.get("name")), []).append(i)
    sb_q_names = {norm(sb[i].get("name")) for i in q_ids if i in sb}

    def compare(ids):
        same = diff = missing = url_same = 0
        for i in ids:
            if i not in sb:
                missing += 1
                continue
            if norm(site[i].get("name")) == norm(sb[i].get("name")):
                same += 1
            else:
                diff += 1
            if (site[i].get("pmda_url") or "") == (sb[i].get("detail_url") or "") and site[i].get("pmda_url"):
                url_same += 1
        return same, diff, missing, url_same

    others = [i for i in site if i not in q_ids]
    big_others = [i for i in others if i >= QUARANTINE_MIN_ID]
    small = [i for i in others if i < QUARANTINE_MIN_ID]

    # 隔離している薬の中身
    dup_live = dup_q_only = nowhere = site_name_in_sb = 0
    offsets = Counter()
    out_rows = []
    for i in sorted(q_ids):
        if i not in sb:
            continue
        sn, bn = norm(site[i].get("name")), norm(sb[i].get("name"))
        if sn == bn:
            continue
        hit = site_name_to_ids.get(bn, [])
        live = [j for j in hit if j not in q_ids]
        if live:
            dup_live += 1
            where = "隔離していない薬に同じ名前あり"
        elif hit:
            dup_q_only += 1
            where = "隔離している別の薬に同じ名前あり"
            offsets[min(hit, key=lambda j: abs(j - i)) - i] += 1
        else:
            nowhere += 1
            where = "サイトに同じ名前なし"
        if sn in sb_q_names:
            site_name_in_sb += 1
        out_rows.append([i, site[i].get("name"), sb[i].get("name"), sb[i].get("maker") or "",
                         where, ",".join(str(j) for j in hit[:5]),
                         site[i].get("pmda_url") or "", sb[i].get("detail_url") or ""])

    with open("/tmp/recheck-names.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "サイトの名前", "Supabaseの名前", "Supabaseのメーカー", "Supabaseの名前がサイトのどこにあるか",
                    "その名前のサイトのid", "サイトのpmda_url", "Supabaseのdetail_url"])
        w.writerows(out_rows)

    q = compare(sorted(q_ids))
    bo = compare(big_others)
    sm = compare(small)
    table = [
        ("Supabase の全件", len(sb)),
        ("サイトの全件", len(site)),
        ("【隔離している薬】", len(q_ids)),
        ("  名前がサイトと Supabase で同じ", q[0]),
        ("  名前が違う", q[1]),
        ("  Supabase に同じ id が無い", q[2]),
        ("  URL（サイトの pmda_url と Supabase の detail_url）が同じ", q[3]),
        ("  名前が違う薬のうち、正しい名前（Supabase）が隔離していない薬にもある＝直すとだぶる", dup_live),
        ("  名前が違う薬のうち、正しい名前が隔離している別の薬にだけある＝隔離の中で入れ替わっている", dup_q_only),
        ("  名前が違う薬のうち、正しい名前がサイトのどこにも無い", nowhere),
        ("  名前が違う薬のうち、サイトの今の名前が Supabase の隔離分のどこかにある", site_name_in_sb),
        ("【隔離していない薬・id 100万以上】", len(big_others)),
        ("  名前が同じ", bo[0]),
        ("  名前が違う", bo[1]),
        ("  Supabase に同じ id が無い", bo[2]),
        ("【id 100万未満の薬】", len(small)),
        ("  名前が同じ", sm[0]),
        ("  名前が違う", sm[1]),
        ("  Supabase に同じ id が無い", sm[2]),
    ]
    lines = ["## 名前のずれの調査（読むだけ）", "", "| 項目 | 件数 |", "|---|---|"]
    for label, n in table:
        print(f"{label}: {n}")
        lines.append(f"| {label.strip()} | {n} |")
    lines += ["", "### 入れ替わりの幅（正しい名前を持つ薬の id − 自分の id、多い順）", ""]
    for off, n in offsets.most_common(12):
        print(f"ずれ {off:+d}: {n} 件")
        lines.append(f"- {off:+d}: {n} 件")
    lines += ["", "### 例（先頭20件）", "", "| id | サイトの名前 | Supabase の名前 | 正しい名前がサイトのどこにあるか |", "|---|---|---|---|"]
    for r0 in out_rows[:20]:
        print("例:", r0[0], "|", r0[1], "|", r0[2], "|", r0[4], r0[5])
        lines.append(f"| {r0[0]} | {r0[1]} | {r0[2]} | {r0[4]}（{r0[5]}） |")
    # 隔離していない薬（id 100万以上）で名前が違うものは、検索に出ている薬なので全件を出す（2026-12-31）。
    # 表記の違いだけか、別の薬かを人が読んで確かめるため。ログ（標準出力）にも出す（司令塔は Artifacts を開けない）。
    def loose(s):
        # 記号・かっこ・長音や中黒のゆれを除き、カタカナ・英字の大小をそろえた形
        t = unicodedata.normalize("NFKC", str(s or "")).lower()
        t = "".join(chr(ord(c) + 0x60) if "\u3041" <= c <= "\u3096" else c for c in t)
        return re.sub(r"[^0-9a-z\u30a1-\u30fa\u4e00-\u9fff]", "", t)

    live_rows = []
    for i in sorted(big_others):
        if i not in sb:
            continue
        sn, bn = norm(site[i].get("name")), norm(sb[i].get("name"))
        if sn == bn:
            continue
        ls, lb = loose(sn), loose(bn)
        if ls == lb:
            kind = "記号・表記の違いだけ"
        elif ls and lb and (ls in lb or lb in ls):
            kind = "片方がもう片方を含む"
        else:
            kind = "別の名前"
        live_rows.append([i, site[i].get("name"), sb[i].get("name"), site[i].get("maker") or "",
                          sb[i].get("maker") or "", kind,
                          site[i].get("pmda_url") or "", sb[i].get("detail_url") or ""])
    kinds = Counter(r0[5] for r0 in live_rows)
    lines += ["", f"### 隔離していない薬（id 100万以上）で名前が違う {len(live_rows)} 品（全件）", ""]
    print(f"\n隔離していない薬（id 100万以上）で名前が違う: {len(live_rows)} 品")
    for k, n in kinds.most_common():
        print(f"  {k}: {n} 品")
        lines.append(f"- {k}: {n} 品")
    lines += ["", "| id | サイトの名前 | Supabase の名前 | サイトのメーカー | Supabase のメーカー | 違いの種類 | URL が同じか |",
              "|---|---|---|---|---|---|---|"]
    for r0 in live_rows:
        url_same = "同じ" if r0[6] and r0[6] == r0[7] else "違う"
        print("検索に出ている薬:", r0[0], "|", r0[1], "|", r0[2], "|", r0[3], "|", r0[4], "|", r0[5], "| URL", url_same)
        lines.append(f"| {r0[0]} | {r0[1]} | {r0[2]} | {r0[3]} | {r0[4]} | {r0[5]} | {url_same} |")
    with open("/tmp/recheck-names-live.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "サイトの名前", "Supabaseの名前", "サイトのメーカー", "Supabaseのメーカー", "違いの種類",
                    "サイトのpmda_url", "Supabaseのdetail_url"])
        w.writerows(live_rows)

    out = os.environ.get("GITHUB_STEP_SUMMARY")
    if out:
        with open(out, "a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")


def recheck(limit, write):
    supa = Supa()
    fet = Fetcher()
    rows = supa.fetch_recheck_targets(limit)
    print(f"[{SCRIPT_VERSION} recheck] 対象 {len(rows)} 件 / "
          f"モード: {'書き込み' if write else '確かめるだけ'}\n")
    fixed = cleared = unknown = errors = 0
    same = 0  # 名前は合っていて、成分も今と同じだった件数
    consecutive_error = 0
    aborted = False
    ex_fixed, ex_cleared, ex_unknown = [], [], []
    # 確かめるだけのときは、サイトに今出ているデータとも id で見比べる（2026-12-27）
    site = site_ings_by_id() if not write else {}
    site_diff = site_name_diff = 0

    for i, row in enumerate(rows, 1):
        name = row.get("name") or f"id={row['id']}"
        kind, html, actual = fet.fetch_with_rev_fallback(row["detail_url"])

        if kind == ERROR:
            errors += 1
            consecutive_error += 1
            print(f"[{i}/{len(rows)}] ! {name} — 通信エラー")
            if consecutive_error >= MAX_CONSECUTIVE_ERROR:
                print(f"\n!! 通信エラーが {MAX_CONSECUTIVE_ERROR} 件連続。中断します。")
                aborted = True
                break
            continue
        consecutive_error = 0

        if kind == EMPTY:
            cleared += 1
            print(f"[{i}/{len(rows)}] × {name} — ページなし → 成分・効能を空に")
            if len(ex_cleared) < 8:
                ex_cleared.append(f"{name}（ページなし）／今の成分: {', '.join(row['ings'][:2])}")
            if write:
                supa.patch(row["id"], {"ings": [], "effect": "", "source": "pmda_mismatch"})
            continue

        parsed = parse_detail(html)
        if not parsed["name"]:
            unknown += 1
            print(f"[{i}/{len(rows)}] ? {name} — ページの製品名が読めない（何もしない）")
            if len(ex_unknown) < 5:
                ex_unknown.append(f"{name} {actual}")
            continue

        if name_matches(row.get("name"), parsed["name"]) and parsed["ings"]:
            fixed += 1
            if parsed["ings"] == row.get("ings"):
                same += 1
            print(f"[{i}/{len(rows)}] ○ {name} — 名前一致・成分{len(parsed['ings'])}件")
            if not write:
                sj = site.get(str(row["id"]), {})
                if sj.get("ings") != parsed["ings"]:
                    site_diff += 1
                if sj.get("name") != row.get("name"):
                    site_name_diff += 1
                print(f"      id={row['id']}")
                print(f"      PMDAのページ: {'、'.join(parsed['ings'])}")
                print(f"      サイトの今 : 「{sj.get('name')}」{'、'.join(sj.get('ings') or [])}")
            if len(ex_fixed) < 8 and parsed["ings"] != row.get("ings"):
                ex_fixed.append(f"{name}：{', '.join(row['ings'][:2])} → {', '.join(parsed['ings'][:2])}")
            if write:
                p = {"ings": parsed["ings"], "source": "pmda_refetch"}
                if parsed["effect"]:
                    p["effect"] = parsed["effect"]
                if parsed["maker"]:
                    p["maker"] = parsed["maker"]
                if parsed["risk_label"]:
                    p["risk_label"] = parsed["risk_label"]
                if parsed["risk"] is not None:
                    p["risk"] = parsed["risk"]
                if actual and actual != row.get("detail_url"):
                    m = RE_DETAIL.search(actual)
                    if m:
                        p["detail_url"], p["rev"] = actual, m.group(2)
                supa.patch(row["id"], p)
            continue

        cleared += 1
        why = "成分表なし" if not parsed["ings"] else f"別の製品「{parsed['name'][:24]}」"
        print(f"[{i}/{len(rows)}] ≠ {name} — {why} → 成分・効能を空に")
        if len(ex_cleared) < 8:
            ex_cleared.append(f"{name}（{why}）／今の成分: {', '.join(row['ings'][:2])}")
        if write:
            supa.patch(row["id"], {"ings": [], "effect": "", "source": "pmda_mismatch"})

    total = fixed + cleared + unknown
    lines = [
        f"## 成分ずれの修理（{'書き込み' if write else '確かめるだけ'}）", "",
        f"- 対象: {len(rows)} 件 ／ リクエスト {fet.requests_made} 回",
        f"- ○ 名前が一致 → ページの内容で上書き: **{fixed}**（うち成分が今と同じ {same}）",
        f"- ≠ 別の製品・ページなし → 成分・効能を空に: **{cleared}**",
    ] + ([
        f"- 名前が一致した薬のうち、サイトに今出ている成分が PMDA のページと違う: **{site_diff}**",
        f"- 名前が一致した薬のうち、サイトと Supabase で同じ id の名前が違う: **{site_name_diff}**",
    ] if not write else []) + [
        f"- ? 製品名が読めない（何もしない）: {unknown}",
        f"- ! 通信エラー: {errors}",
    ]
    if total:
        lines.append(f"- 一致した割合: {fixed / total * 100:.0f}%")
    if aborted:
        lines.append("\n> **通信エラー連続により中断しました。** 時間を空けて再実行してください。")
    for title, ex in (("上書きの例（今 → 正しい）", ex_fixed), ("空にする例", ex_cleared), ("製品名が読めなかった例", ex_unknown)):
        if ex:
            lines += ["", f"### {title}", ""] + [f"- {x}" for x in ex]
    text = "\n".join(lines)
    print("\n" + text)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(text + "\n")


if __name__ == "__main__":
    main()
