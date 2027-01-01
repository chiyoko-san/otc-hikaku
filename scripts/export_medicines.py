#!/usr/bin/env python3
"""
Supabase の medicines テーブル → data/medicines.json の空欄を埋める。

モード（--mode）:
  overrides-only  Supabase に触らず、data/medicines-overrides.json の手直しだけ反映する
  preview         Supabase を読んで「何がどれだけ埋まるか」を報告するだけ。ファイルは書かない
  apply           空欄の穴埋め＋手直しを data/medicines.json に書く（毎週の自動実行もこれ）

守ること:
  - 入っている値は上書きしない（空欄だけ埋める）。例外は overrides の patch（手直しが最優先）と、下の「修理」
  - 修理（2026-11）: Supabase で source が pmda_refetch / pmda_mismatch になった薬は、成分ずれを
    pmda_backfill_v2.py --recheck で直したもの。ings・effect・risk・maker・source を Supabase の値で上書きし、
    成分から決まる drowsy・warnIngs・note・noteType・symptoms・cat も作り直す
  - JSON に無い薬（id）は追加しない。件数と例だけ報告する
  - 列名は大文字小文字と _ - の違いを無視して対応づける（risk_class と riskClass は同じ列）
  - 型が違う値（JSON は配列なのに Supabase は文字列、など）は埋めずに報告する
  - 同じ id でも名前が違う薬は、穴埋めも修理もしない（2026-12-31）。サイトと Supabase で同じ id に
    別の薬が入っている行があり（検索に出ている薬で 110品、隔離している薬で 3,216品）、id だけで
    突き合わせると別の薬の値が入るため。件数と例を報告する
"""
import argparse
import collections
import json
import os
import re
import sys
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
JSON_PATH = ROOT / "data" / "medicines.json"
OVERRIDES_PATH = ROOT / "data" / "medicines-overrides.json"
TABLE = "medicines"
ID_KEY = "id"
PAGE = 1000

lines: list[str] = []


def out(s: str = "") -> None:
    print(s)
    lines.append(s)


def flush_summary() -> None:
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")


# ---------- 判定の小道具 ----------

def is_empty(v) -> bool:
    if v is None:
        return True
    if isinstance(v, str):
        return v.strip() == ""
    if isinstance(v, (list, dict)):
        return len(v) == 0
    return False


def norm_name(v) -> str:
    """名前の見比べ用: 全角半角をそろえ、空白を除く（pmda_backfill_v2.py の recheck_names と同じ）"""
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(v or "")))


def same_medicine(m: dict, r: dict) -> bool:
    """同じ id の JSON の薬と Supabase の行が、同じ薬か（名前で見る）。
    どちらかに名前が無いときは、これまでどおり同じ薬として扱う"""
    a, b = norm_name(m.get("name")), norm_name(r.get("name"))
    if not a or not b:
        return True
    return a == b


def norm_key(k: str) -> str:
    return k.replace("_", "").replace("-", "").lower()


def type_tag(v) -> str:
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, (int, float)):
        return "number"
    if isinstance(v, str):
        return "text"
    if isinstance(v, list):
        return "list"
    if isinstance(v, dict):
        return "object"
    return "other"


def short(v, n: int = 80) -> str:
    s = json.dumps(v, ensure_ascii=False)
    return s if len(s) <= n else s[: n - 1] + "…"


# ---------- 読み書き ----------

def load_medicines():
    raw = JSON_PATH.read_text(encoding="utf-8")
    data = json.loads(raw)
    if isinstance(data, list):
        return data, data, raw
    if isinstance(data, dict):
        for k in ("medicines", "items", "data"):
            if isinstance(data.get(k), list):
                return data, data[k], raw
        for v in data.values():
            if isinstance(v, list) and v and isinstance(v[0], dict):
                return data, v, raw
    sys.exit("medicines.json の形が想定外です（薬の一覧が見つかりません）")


def dump_like(root, raw: str) -> str:
    """元のファイルの書き方（インデント有無）に合わせて書き出す"""
    m = re.search(r"\n( +)\S", raw[:5000])
    if m:
        s = json.dumps(root, ensure_ascii=False, indent=len(m.group(1)))
    else:
        s = json.dumps(root, ensure_ascii=False, separators=(",", ":"))
    return s + ("\n" if raw.endswith("\n") else "")


def load_overrides() -> dict:
    if not OVERRIDES_PATH.exists():
        return {}
    return json.loads(OVERRIDES_PATH.read_text(encoding="utf-8"))


def fetch_supabase(test_json: str | None):
    if test_json:  # 手元での動作確認用
        return json.loads(Path(test_json).read_text(encoding="utf-8"))
    url = os.environ.get("SUPABASE_URL") or os.environ.get("NEXT_PUBLIC_SUPABASE_URL")
    key = os.environ.get("SUPABASE_SERVICE_KEY") or os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    if not url or not key:
        out("❌ Supabase の URL か鍵が見つかりません。GitHub の Secrets に "
            "`SUPABASE_URL` と `SUPABASE_SERVICE_KEY` があるか確認してください。")
        flush_summary()
        sys.exit(1)
    rows, start = [], 0
    while True:
        req = urllib.request.Request(
            f"{url.rstrip('/')}/rest/v1/{TABLE}?select=*&order={ID_KEY}.asc",
            headers={
                "apikey": key,
                "Authorization": f"Bearer {key}",
                "Range-Unit": "items",
                "Range": f"{start}-{start + PAGE - 1}",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                batch = json.loads(r.read())
        except urllib.error.HTTPError as e:
            out(f"❌ Supabase の読み込みに失敗しました（HTTP {e.code}）: {e.read()[:300]!r}")
            flush_summary()
            sys.exit(1)
        rows += batch
        if len(batch) < PAGE:
            break
        start += PAGE
    return rows


# ---------- 本体 ----------

def ingredient_keys(keys) -> list[str]:
    return [k for k in keys
            if norm_key(k) == "ings" or any(w in norm_key(k) for w in ("ingredient", "成分", "component"))]


def fill_from_supabase(meds: list[dict], sb_rows: list[dict], zero_empty: set[str]) -> dict:
    json_keys: list[str] = []
    for m in meds:
        for k in m:
            if k not in json_keys:
                json_keys.append(k)
    sb_keys: list[str] = []
    for r in sb_rows:
        for k in r:
            if k not in sb_keys:
                sb_keys.append(k)

    sb_by_norm: dict[str, str] = {}
    for k in sb_keys:
        sb_by_norm.setdefault(norm_key(k), k)
    keymap = {k: sb_by_norm[norm_key(k)] for k in json_keys
              if norm_key(k) in sb_by_norm and k != ID_KEY}

    # JSON 側で各列が普段どの型か（空でない値の多数決）
    expected: dict[str, str] = {}
    for k in json_keys:
        counts: dict[str, int] = {}
        for m in meds:
            v = m.get(k)
            if not is_empty(v):
                t = type_tag(v)
                counts[t] = counts.get(t, 0) + 1
        if counts:
            expected[k] = max(counts, key=counts.get)

    sb_by_id = {str(r.get(ID_KEY)): r for r in sb_rows}
    json_ids = {str(m.get(ID_KEY)) for m in meds}

    stats = {k: {"filled": 0, "mismatch": 0, "example": None, "mismatch_example": None} for k in keymap}
    touched_ids: set[str] = set()
    ing_keys = ingredient_keys(json_keys)
    ing_empty_before = {k: sum(1 for m in meds if is_empty(m.get(k))) for k in ing_keys}

    name_diff: list[tuple] = []
    renamed_held = 0
    for m in meds:
        sid = str(m.get(ID_KEY))
        r = sb_by_id.get(sid)
        if not r:
            continue
        if not same_medicine(m, r):
            # 同じ id に別の薬が入っている。別の薬の値で埋めない
            name_diff.append((sid, m.get("name"), r.get("name")))
            continue
        if m.get("_renamed_from") is not None and m.get("source") == "pmda":
            # rename-apply で名前をそろえた隔離中の薬。隔離を外すまでは穴埋めしない
            # （症状が埋まると、確かめる前に症状ページへ出てしまう）
            renamed_held += 1
            continue
        for jk, sk in keymap.items():
            cur = m.get(jk)
            empty_now = is_empty(cur) or (jk in zero_empty and cur == 0)
            if not empty_now:
                continue
            new = r.get(sk)
            if is_empty(new) or (jk in zero_empty and new == 0):
                continue
            want = expected.get(jk)
            if want and type_tag(new) != want:
                st = stats[jk]
                st["mismatch"] += 1
                st["mismatch_example"] = st["mismatch_example"] or (sid, want, type_tag(new), new)
                continue
            m[jk] = new
            st = stats[jk]
            st["filled"] += 1
            st["example"] = st["example"] or (sid, new)
            touched_ids.add(sid)

    ing_empty_after = {k: sum(1 for m in meds if is_empty(m.get(k))) for k in ing_keys}
    only_sb = [r for r in sb_rows if str(r.get(ID_KEY)) not in json_ids]

    return {
        "json_keys": json_keys, "sb_keys": sb_keys, "keymap": keymap,
        "unmatched_json": [k for k in json_keys if k not in keymap and k != ID_KEY],
        "unmatched_sb": [k for k in sb_keys if norm_key(k) not in {norm_key(j) for j in json_keys}],
        "stats": stats, "touched": len(touched_ids),
        "matched_ids": len(json_ids & set(sb_by_id)),
        "ing_keys": ing_keys, "ing_before": ing_empty_before, "ing_after": ing_empty_after,
        "only_sb": only_sb,
        "name_diff": name_diff,
        "renamed_held": renamed_held,
    }


REPAIR_SOURCES = {"pmda_refetch", "pmda_mismatch"}
REPAIR_FIELDS = ("ings", "effect", "risk", "maker", "source")


def _load_enrich_rules():
    """scraper/pmda_selenium.py と同じ判定（警告成分・眠気成分・分類・症状）を読み込む。
    selenium を import しないで済むよう、定数だけをソースから取り出す"""
    import ast
    src = (ROOT / "scraper" / "pmda_selenium.py").read_text(encoding="utf-8")
    want = {"WARN_CHECK", "DROWSY_CHECK", "CAT_MAP", "SYM_MAP"}
    found = {}
    for node in ast.parse(src).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            n = node.targets[0].id
            if n in want:
                found[n] = ast.literal_eval(node.value)
    return found


def _enrich(m: dict, rules: dict) -> None:
    ings = m.get("ings") or []
    effect = m.get("effect") or ""
    ing_str = " ".join(str(i) for i in ings)
    warn = [w for w in rules.get("WARN_CHECK", []) if w in ing_str]
    m["drowsy"] = any(k in ing_str for k in rules.get("DROWSY_CHECK", []))
    m["warnIngs"] = warn
    if effect or ings:
        text = f"{effect} {ing_str} {m.get('name', '')}"
        for cid, kws in rules.get("CAT_MAP", []):
            if any(k in text for k in kws):
                m["cat"] = cid
                break
    if "SYM_MAP" in rules:
        m["symptoms"] = [sym for sym, kws in rules["SYM_MAP"] if any(k in effect for k in kws)]
    notes = []
    for w in warn:
        if "アリルイソプロピルアセチル尿素" in w:
            notes.append("⚠ア尿素含有：2023年AU全面規制・2025年KR麻薬類指定。依存リスクあり。")
        elif "コデイン" in w or "ジヒドロコデイン" in w:
            notes.append("⚠コデイン系：12歳未満禁忌。依存リスクあり。")
        elif "ブロムワレリル" in w:
            notes.append("⚠ブロム尿素含有：依存性成分。連用注意。")
    notes = list(dict.fromkeys(notes))
    m["note"] = " ".join(notes)
    m["noteType"] = "danger" if any("禁忌" in n or "依存" in n for n in notes) else ("warn" if notes else "nn")


def repair_from_supabase(meds: list[dict], sb_rows: list[dict]) -> dict:
    """成分ずれを直した薬（source が pmda_refetch / pmda_mismatch）を Supabase の値で上書きする"""
    sb_by_id = {str(r.get(ID_KEY)): r for r in sb_rows if r.get("source") in REPAIR_SOURCES}
    rules = _load_enrich_rules() if sb_by_id else {}
    res = {"refetch": 0, "mismatch": 0, "examples": [], "name_diff": 0, "name_diff_examples": []}
    for m in meds:
        r = sb_by_id.get(str(m.get(ID_KEY)))
        if not r or m.get("source") == r.get("source"):
            continue  # 修理の対象外か、すでに反映済み
        if not same_medicine(m, r):
            # 同じ id に別の薬が入っている。上書きすると名前だけ古いまま中身が別の薬になるので、修理しない
            res["name_diff"] += 1
            if len(res["name_diff_examples"]) < 5:
                res["name_diff_examples"].append(f"id {m.get(ID_KEY)}: JSON「{m.get('name', '')}」／Supabase「{r.get('name', '')}」")
            continue
        before = list(m.get("ings") or [])[:2]
        for k in REPAIR_FIELDS:
            if k in r:
                m[k] = r[k] if r[k] is not None else ([] if k == "ings" else ("" if k in ("effect", "maker") else r[k]))
        if r.get("detail_url"):
            m["pmda_url"] = r["detail_url"]
        _enrich(m, rules)
        res["refetch" if r["source"] == "pmda_refetch" else "mismatch"] += 1
        if len(res["examples"]) < 5:
            res["examples"].append(f"{m.get('name', '')}：{', '.join(map(str, before))} → {', '.join(map(str, (m.get('ings') or [])[:2])) or '（空）'}")
    return res


def apply_overrides(meds: list[dict], ov: dict) -> tuple[int, int, int]:
    dels = {str(i) for i in ov.get("delete_ids", [])}
    before = len(meds)
    meds[:] = [m for m in meds if str(m.get(ID_KEY)) not in dels]
    removed = before - len(meds)
    patched = 0
    for sid, fields in (ov.get("patch") or {}).items():
        for m in meds:
            if str(m.get(ID_KEY)) == str(sid):
                m.update(fields)
                patched += 1
    existing = {str(m.get(ID_KEY)) for m in meds}
    added = 0
    for rec in ov.get("add") or []:
        if str(rec.get(ID_KEY)) not in existing:
            meds.append(rec)
            existing.add(str(rec.get(ID_KEY)))
            added += 1
    return removed, patched, added


def report_fill(res: dict, meds: list[dict]) -> None:
    out(f"- JSON の薬: {len(meds):,} 件 ／ Supabase と id が一致: {res['matched_ids']:,} 件")
    out(f"- 空欄が1つ以上埋まった薬: **{res['touched']:,} 件**")
    if res.get("renamed_held"):
        out(f"- 名前をそろえた隔離中の薬（隔離を外すまで穴埋めしない）: **{res['renamed_held']:,} 件**")
    nd = res.get("name_diff") or []
    out(f"- 同じ id でも名前が違うので、穴埋めを見送った薬: **{len(nd):,} 件**")
    if nd:
        ex = [f"id {sid}: JSON「{a}」／Supabase「{b}」" for sid, a, b in nd[:5]]
        out(f"  - 例: {' ／ '.join(ex)}")
    for k in res["ing_keys"]:
        b, a = res["ing_before"][k], res["ing_after"][k]
        out(f"- 成分の列 `{k}` が空の薬: {b:,} → **{a:,}** 件（{b - a:,} 件埋まる）")
    if not res["ing_keys"]:
        out("- ⚠️ 成分らしい列名が JSON に見つかりませんでした（下の列一覧を確認）")
    out("")
    out("### 列ごとの穴埋め")
    out("| JSON の列 | Supabase の列 | 埋めた | 型違いで見送り | 例 |")
    out("|---|---|---:|---:|---|")
    for jk, sk in res["keymap"].items():
        st = res["stats"][jk]
        ex = ""
        if st["example"]:
            ex = f"id {st['example'][0]}: {short(st['example'][1], 50)}"
        if st["mismatch_example"]:
            sid, want, got, v = st["mismatch_example"]
            ex += f"（型違い例 id {sid}: JSONは{want}、Supabaseは{got} {short(v, 40)}）"
        out(f"| `{jk}` | `{sk}` | {st['filled']:,} | {st['mismatch']:,} | {ex} |")
    out("")
    out(f"- JSON にあって Supabase に無い列: {', '.join(f'`{k}`' for k in res['unmatched_json']) or 'なし'}")
    out(f"- Supabase にあって JSON に無い列: {', '.join(f'`{k}`' for k in res['unmatched_sb']) or 'なし'}")
    only = res["only_sb"]
    out(f"- Supabase にだけある薬（今回は追加しない）: {len(only):,} 件")
    if only:
        name_k = next((k for k in only[0] if "name" in norm_key(k) or "名" in k), None)
        ex = [f"{r.get(ID_KEY)} {r.get(name_k, '')}" for r in only[:5]]
        out(f"  - 例: {' ／ '.join(ex)}")


# ---------- 名前の置き換えの下見（読むだけ） ----------

QUARANTINE_MIN_ID = 1_000_000   # lib/indexable.ts の isQuarantinedMedicine と同じ決まり（id 100万以上 かつ source が pmda）


def _first(row: dict, keys) -> str:
    for k in keys:
        v = row.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return ""


def _ing_set(v) -> frozenset:
    """成分の見比べ用: かっこ（分量）を外し、全角半角と空白をそろえた名前の集まり"""
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            v = re.split(r"[、,，\n]", v)
    names = set()
    for x in v or []:
        if isinstance(x, dict):
            x = x.get("name") or x.get("成分") or ""
        n = norm_name(re.sub(r"[(（][^)）]*[)）]", "", str(x or "")))
        if n:
            names.add(n)
    return frozenset(names)


def rename_preview(meds: list[dict], sb_rows: list[dict]) -> None:
    """検索に出していない薬（隔離中）について、名前を Supabase の同じ id の名前に置き換えたらどうなるかを数える。
    何も書き換えない。2027-01-01 の調べで、隔離中の行は「名前・メーカーはその薬、成分・効能は別の薬」のまざった行だと分かった。
    置き換えてよいのは、成分が Supabase の同じ id と一致する行（＝行の中身が Supabase 側の薬）だけ、という前提を確かめる"""
    sb_by_id = {str(r.get(ID_KEY)): r for r in sb_rows}
    cols = sorted({k for r in sb_rows[:50] for k in r})
    ing_cols = ingredient_keys(cols)
    out("### 名前の置き換えの下見（読むだけ。ファイルも Supabase も書き換えていません）")
    out(f"- Supabase の列: {', '.join(cols)}")
    out(f"- 成分として見た列: {', '.join(ing_cols) or '（見つからない）'}")

    quarantined = [m for m in meds if isinstance(m.get(ID_KEY), int) and m[ID_KEY] >= QUARANTINE_MIN_ID and m.get("source") == "pmda"]
    q_ids = {id(m) for m in quarantined}
    live_names = collections.Counter(norm_name(m.get("name")) for m in meds if id(m) not in q_ids)
    q_names = collections.Counter(norm_name(m.get("name")) for m in quarantined)

    rows = []           # (区分, id, JSON の名前, Supabase の名前, メーカー同じか, だぶり)
    cnt = collections.Counter()
    new_names = collections.Counter()
    for m in quarantined:
        r = sb_by_id.get(str(m[ID_KEY]))
        if not r:
            cnt["Supabase に同じ id が無い"] += 1
            rows.append(("id無し", m[ID_KEY], m.get("name", ""), "", "", ""))
            continue
        a, b = norm_name(m.get("name")), norm_name(r.get("name"))
        if a == b:
            cnt["名前が同じ（置き換え不要）"] += 1
            continue
        sb_ings = frozenset().union(*[_ing_set(r.get(c)) for c in ing_cols]) if ing_cols else frozenset()
        same_ings = bool(sb_ings) and _ing_set(m.get("ings")) == sb_ings
        maker_same = norm_name(m.get("maker")) == norm_name(_first(r, ("maker", "manufacturer", "company", "seller")))
        if not same_ings:
            cnt["名前も成分も違う（置き換えない）"] += 1
            rows.append(("成分も違う", m[ID_KEY], m.get("name", ""), r.get("name", ""), "同" if maker_same else "違", ""))
            continue
        dup = "検索に出ている薬と同じ名前" if live_names[b] else ("隔離中の別の行と同じ名前" if q_names[b] else "サイトに無い名前")
        new_names[b] += 1
        cnt["名前が違い、成分は一致（置き換えの候補）"] += 1
        cnt[f"  うち {dup}"] += 1
        cnt["  うち メーカーは今も同じ" if maker_same else "  うち メーカーも違う"] += 1
        rows.append(("候補", m[ID_KEY], m.get("name", ""), r.get("name", ""), "同" if maker_same else "違", dup))

    out(f"- 隔離中の薬（id {QUARANTINE_MIN_ID:,} 以上・source が pmda）: **{len(quarantined):,} 件**")
    order = ["名前が同じ（置き換え不要）", "名前が違い、成分は一致（置き換えの候補）", "  うち 隔離中の別の行と同じ名前",
             "  うち 検索に出ている薬と同じ名前", "  うち サイトに無い名前", "  うち メーカーは今も同じ", "  うち メーカーも違う",
             "名前も成分も違う（置き換えない）", "Supabase に同じ id が無い"]
    for k in order + [k for k in cnt if k not in order]:
        if k in cnt:
            out(f"- {k}: **{cnt[k]:,} 件**")
    clash = sum(v for v in new_names.values() if v > 1)
    out(f"- 置き換え後の名前が、候補どうしで重なる: **{clash:,} 件**（{sum(1 for v in new_names.values() if v > 1):,} 種類の名前）")
    out("")
    out("例（最大40件）: 区分｜id｜今の名前 → Supabase の名前｜メーカー｜置き換え後の名前がどこにあるか")
    for kind in ("候補", "成分も違う", "id無し"):
        for r in [x for x in rows if x[0] == kind][: (30 if kind == "候補" else 5)]:
            out(f"- {r[0]}｜{r[1]}｜{short(r[2], 30)} → {short(r[3], 30)}｜{r[4]}｜{r[5]}")
    out("")
    # 全件はログにだけ出す（Step Summary には載せない）
    print("--- 全件（ログのみ） ---")
    for r in rows:
        print("\t".join(str(x) for x in r))
    print("--- 全件ここまで ---")


# ---------- 名前の置き換え（隔離中の薬だけ。Supabase は読むだけ） ----------

RENAME_COPY = ("name", "maker", "risk", "itype", "effect", "pmda_id", "asin", "rakuten_url", "price")   # Supabase の同じ名前の列から写す
RENAME_ALLOWED = set(RENAME_COPY) | {"pmda_url", "seller", "amazon_tag", "price_updated_at", "drowsy", "warnIngs", "cat",
                                     "note", "noteType", "_renamed_from"}


_NAME_EFFECT = (("かぜ|感冒", "かぜ|感冒"), ("胃腸", "胃"), ("点眼|目薬", "目|眼"), ("便秘", "便秘"), ("水虫", "水虫|みずむし"))


def _eye_mismatch(rows: list[dict]) -> tuple[int, int]:
    """つじつまの目安: 名前に「かぜ・胃腸・点眼・便秘・水虫」などの言葉があるのに、効能にそれらしい言葉が無い行の数と、名前に言葉がある行の数"""
    bad = total = 0
    for m in rows:
        name, effect = str(m.get("name") or ""), str(m.get("effect") or "")
        for n_pat, e_pat in _NAME_EFFECT:
            if re.search(n_pat, name):
                total += 1
                bad += 0 if re.search(e_pat, effect) else 1
                break
    return bad, total


def _site_slugs(names: list[str]) -> list[list[str]]:
    """サイトと同じ関数（lib/slug.ts をコンパイルしたもの）で、名前の並びからページの住所を出す。
    SLUG_JS_DIR に slug.js のあるフォルダを渡す。用意できていなければ、確かめられないので止める"""
    import subprocess
    d = os.environ.get("SLUG_JS_DIR", "")
    if not d or not (Path(d) / "slug.js").exists():
        raise SystemExit("❌ ページの住所を確かめる道具がありません（SLUG_JS_DIR に lib/slug.ts をコンパイルした slug.js のフォルダを指定）")
    r = subprocess.run(["node", str(ROOT / "scripts" / "slug_tool.js"), d], input=json.dumps(names, ensure_ascii=False),
                       capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        raise SystemExit(f"❌ ページの住所の計算に失敗しました: {r.stderr[:300]}")
    return json.loads(r.stdout)


def rename_apply(meds: list[dict], sb_rows: list[dict]) -> int:
    """隔離中の薬のうち「名前は違うが成分は Supabase の同じ id と一致する」行を、丸ごと Supabase 側の薬にそろえる。
    行の成分・効能はすでに Supabase 側の薬のものなので、名前・メーカー・区分・PMDA の番号と URL・購入リンクを写し、
    眠気・警告成分・分類・注意書きを成分と効能から付け直す（症状は今のまま）。source は pmda のまま（＝隔離は外さない）。
    だぶりを作らないため、置き換え後の名前がほかの薬と重なる行は置き換えない"""
    sb_by_id = {str(r.get(ID_KEY)): r for r in sb_rows}
    cols = {k for r in sb_rows[:50] for k in r}
    ing_cols = ingredient_keys(sorted(cols))
    quarantined = [m for m in meds if isinstance(m.get(ID_KEY), int) and m[ID_KEY] >= QUARANTINE_MIN_ID and m.get("source") == "pmda"]
    q_obj = {id(m) for m in quarantined}
    before = {id(m): json.dumps(m, ensure_ascii=False, sort_keys=True) for m in meds}
    eye_before = _eye_mismatch(quarantined)

    cand: dict[int, dict] = {}      # id(m) → Supabase の行
    skip = collections.Counter()
    for m in quarantined:
        r = sb_by_id.get(str(m[ID_KEY]))
        if not r:
            skip["Supabase に同じ id が無い"] += 1
            continue
        if norm_name(m.get("name")) == norm_name(r.get("name")):
            skip["名前が同じ（置き換え不要）"] += 1
            continue
        sb_ings = frozenset().union(*[_ing_set(r.get(c)) for c in ing_cols]) if ing_cols else frozenset()
        if not sb_ings or _ing_set(m.get("ings")) != sb_ings:
            skip["名前も成分も違う"] += 1
            continue
        if not norm_name(r.get("name")):
            skip["Supabase の名前が空"] += 1
            continue
        cand[id(m)] = r

    # 検索に出ている薬と同じ名前になる行は置き換えない（同じ薬が2つ見えてしまうのを避ける）。
    # 隔離中の薬どうしで名前が重なるのは許す（どちらも検索に出ておらず、あとで隔離を外すときに整理する）。
    # 連鎖して外さないこと: 隔離中の名前は入れ替わりなので、1件外すたびに「その名前を受け取るはずの行」も外すと、ほとんど全部が外れる
    live_names = {norm_name(m.get("name")) for m in meds if id(m) not in q_obj}
    for m in quarantined:
        if id(m) in cand and norm_name(cand[id(m)].get("name")) in live_names:
            del cand[id(m)]
            skip["置き換え後の名前が、検索に出ている薬と同じ"] += 1
    slugs_before = _site_slugs([m.get("name", "") for m in meds])

    rules = _load_enrich_rules()
    changed_fields = collections.Counter()
    examples = []
    for m in quarantined:
        r = cand.get(id(m))
        if not r:
            continue
        old = dict(m)
        m["_renamed_from"] = old.get("name", "")
        for k in RENAME_COPY:
            if k not in r:
                continue
            v = r[k]
            if k in ("name", "maker", "effect", "pmda_id", "asin", "rakuten_url"):
                v = v if isinstance(v, str) else ""
                if k in ("name", "effect") and not v.strip():
                    continue            # 名前と効能は空で上書きしない
            elif k == "risk" and not (v is None or (isinstance(v, (int, float)) and not isinstance(v, bool))):
                continue
            elif k == "itype" and not (isinstance(v, str) and v):
                continue
            elif k == "price" and not (v is None or isinstance(v, (int, float))):
                continue
            m[k] = v
        if isinstance(r.get("detail_url"), str) and r["detail_url"]:
            m["pmda_url"] = r["detail_url"]
        if "seller" in m:
            del m["seller"]             # 発売元は前の名前の薬のもの。Supabase に列が無いので消す
        for k in ("amazon_tag", "price_updated_at"):
            if k in m and not m.get("asin"):
                m[k] = ""
        _enrich(m, rules)
        # 症状は付け直さない（今のまま）。症状が入ると症状ページの一覧に出るようになり、確かめる前に見える場所が増えるため。
        # 隔離を外すときに、あらためて付ける
        if "symptoms" in old:
            m["symptoms"] = old["symptoms"]
        else:
            m.pop("symptoms", None)
        for k in set(old) | set(m):
            if old.get(k) != m.get(k):
                changed_fields[k] += 1
        if len(examples) < 12:
            examples.append(f"id {m[ID_KEY]}: 「{old.get('name', '')}／{old.get('maker', '')}」→「{m['name']}／{m.get('maker', '')}」 成分 {short((m.get('ings') or [])[:2], 50)}")

    # ---- 書き換えたのが狙った行と項目だけかを確かめる（違えば止める） ----
    touched = 0
    for m in meds:
        now = json.dumps(m, ensure_ascii=False, sort_keys=True)
        if now == before[id(m)]:
            continue
        touched += 1
        if id(m) not in q_obj or id(m) not in cand:
            raise SystemExit(f"❌ 対象でない薬が変わっています: id {m.get(ID_KEY)}")
        was = json.loads(before[id(m)])
        bad = {k for k in set(was) | set(m) if was.get(k) != m.get(k)} - RENAME_ALLOWED
        if bad:
            raise SystemExit(f"❌ 変えてはいけない項目が変わっています: id {m.get(ID_KEY)} {sorted(bad)}")
        if was.get(ID_KEY) != m.get(ID_KEY) or m.get("source") != "pmda" or was.get("ings") != m.get("ings"):
            raise SystemExit(f"❌ id・source・成分が変わっています: id {m.get(ID_KEY)}")
    clash = sum(1 for m in quarantined if id(m) in cand and norm_name(m.get("name")) in live_names)
    if clash:
        raise SystemExit(f"❌ 検索に出ている薬と同じ名前の行が {clash} 件できています")
    # ページの住所（slug）は名前から作られ、同じ slug は並び順で番号が付く。検索に出ている薬の住所が1つも変わらないことを、サイトと同じ関数で確かめる
    slugs_after = _site_slugs([m.get("name", "") for m in meds])
    moved = [m for m, b, a in zip(meds, slugs_before, slugs_after) if id(m) not in q_obj and b[1] != a[1]]
    if moved:
        raise SystemExit(f"❌ 検索に出ている薬のページの住所が {len(moved)} 件変わります（例: {moved[0].get('name')}）。置き換えを中止します")
    q_dup = collections.Counter(norm_name(m.get("name")) for m in quarantined)
    q_dup_kinds = sum(1 for v in q_dup.values() if v > 1)
    eye_after = _eye_mismatch(quarantined)

    out("### 名前の置き換え（隔離中の薬だけ。Supabase は読むだけ。source は pmda のまま＝検索には出さない）")
    out(f"- 隔離中の薬: {len(quarantined):,} 件 ／ **置き換えた: {len(cand):,} 件**（変わった行を数え直すと {touched:,} 件）")
    for k, v in skip.items():
        out(f"- 置き換えなかった — {k}: {v:,} 件")
    out("- 変わった項目と件数: " + "、".join(f"{k} {v:,}" for k, v in sorted(changed_fields.items(), key=lambda x: -x[1])))
    out(f"- つじつまの目安（名前に「かぜ・胃腸・点眼・便秘・水虫」があるのに、効能にその言葉が無い行）: {eye_before[0]}/{eye_before[1]} → **{eye_after[0]}/{eye_after[1]}**")
    out(f"- 隔離中の薬どうしで名前が重なっているもの: {q_dup_kinds:,} 種類（どれも検索に出ていない）")
    out(f"- 確かめたこと: 変わったのは対象の行だけ／変わった項目は決めた範囲だけ／id・source・成分は変わっていない／"
        f"検索に出ている薬と同じ名前の行はできていない／検索に出ている薬 {len(meds) - len(quarantined):,} 件のページの住所は1つも変わっていない")
    out("")
    out("例:")
    for e in examples:
        out(f"- {e}")
    out("")
    return len(cand)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["overrides-only", "preview", "apply", "rename-preview", "rename-apply"], default="preview")
    ap.add_argument("--supabase-json", help="（動作確認用）Supabase の代わりに読む JSON")
    args = ap.parse_args()

    root, meds, raw = load_medicines()
    ov = load_overrides()
    zero_empty = set(ov.get("treat_zero_as_empty") or [])

    out(f"## medicines.json 書き出し（mode: {args.mode}）")
    out("")

    if args.mode == "rename-preview":
        sb = fetch_supabase(args.supabase_json)
        out(f"- Supabase `{TABLE}`: {len(sb):,} 行 ／ サイト: {len(meds):,} 件")
        rename_preview(meds, sb)
        out("👀 下見なのでファイルは書いていません。")
        flush_summary()
        return

    if args.mode == "rename-apply":
        sb = fetch_supabase(args.supabase_json)
        out(f"- Supabase `{TABLE}`: {len(sb):,} 行 ／ サイト: {len(meds):,} 件")
        n = rename_apply(meds, sb)
        new_raw = dump_like(root, raw)
        if n and new_raw != raw:
            JSON_PATH.write_text(new_raw, encoding="utf-8")
            out(f"✅ data/medicines.json を書き換えました（薬 {len(meds):,} 件のうち {n:,} 件）。")
        else:
            out("変更はありませんでした。")
        flush_summary()
        return

    if args.mode in ("preview", "apply"):
        sb = fetch_supabase(args.supabase_json)
        out(f"- Supabase `{TABLE}`: {len(sb):,} 行")
        rep = repair_from_supabase(meds, sb)
        if rep["refetch"] or rep["mismatch"]:
            out("### 成分ずれの修理（pmda_backfill_v2.py --recheck の結果）")
            out(f"- 正しい成分で上書き: **{rep['refetch']:,} 件** ／ 別の製品だったので空に: **{rep['mismatch']:,} 件**")
            for e in rep["examples"]:
                out(f"  - {e}")
            out("")
        if rep["name_diff"]:
            out(f"- 同じ id でも名前が違うので、修理を見送った薬: **{rep['name_diff']:,} 件**")
            for e in rep["name_diff_examples"]:
                out(f"  - {e}")
            out("")
        res = fill_from_supabase(meds, sb, zero_empty)
        report_fill(res, meds)
        out("")

    if args.mode == "preview":
        out("👀 preview なのでファイルは書いていません。")
        flush_summary()
        return

    removed, patched, added = apply_overrides(meds, ov)
    out(f"### 手直し（medicines-overrides.json）")
    out(f"- 削除 {removed} 件 ／ 上書き {patched} 件 ／ 追加 {added} 件")

    new_raw = dump_like(root, raw)
    if new_raw == raw:
        out("")
        out("変更はありませんでした。")
    else:
        JSON_PATH.write_text(new_raw, encoding="utf-8")
        out("")
        out(f"✅ data/medicines.json を書き換えました（薬 {len(meds):,} 件）。")
    flush_summary()


if __name__ == "__main__":
    main()
