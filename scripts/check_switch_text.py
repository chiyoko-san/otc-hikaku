#!/usr/bin/env python3
"""
切替ページ文章の「照合係」。

下書き係（scripts/draft_switch_text.py）が書いた「処方薬との違い」の文章を、
別の Claude が添付文書と突き合わせる。書いた本人には照合させない（自己採点を避ける）。

やること:
  1. 今回の下書き（main に無い薬の文章）を1薬ずつ取り出す
  2. 文章を「確認が要る事実」（量・回数・年齢・日数・適応・使えない人・製品名・制度）に分ける
  3. web 検索で添付文書を開き、1つずつ 合っている／食い違う／確認できない を付ける
  4. 判定:
       pass  … 全部合っている → そのまま残す
       fixed … 食い違い・確認できない所だけ直した版を残す（数字は根拠にあるものだけ。新しい事実は足さない）
       hold  … 直せない → その薬は data/switch-text.json から外す（公開されない）
  5. 結果を data/switch-text-checks.json（照合の記録）と check_summary.md（PR 本文用）に書く

モデルの答えはそのまま信じない。下の「機械の検査」に通らなければ hold にする。

使い方:
  python scripts/check_switch_text.py                 # main と比べて増えた薬を照合
  python scripts/check_switch_text.py --slugs a,b     # その薬だけ
  python scripts/check_switch_text.py --selftest      # API を使わず、機械の検査だけ試す
環境変数:
  ANTHROPIC_API_KEY（必須）、SWITCH_CHECK_MODEL（既定は下書き係と同じ）
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import draft_switch_text as drafter  # noqa: E402  下書き係と同じ材料・同じ検査を使う

TEXT_JSON = ROOT / "data" / "switch-text.json"
CHECKS_JSON = ROOT / "data" / "switch-text-checks.json"
SUMMARY_MD = ROOT / "check_summary.md"
JST = timezone(timedelta(hours=9))
MODEL = os.environ.get("SWITCH_CHECK_MODEL", drafter.MODEL)
FIELDS = ("same", "differs", "caution")
MIN_CLAIMS = 3          # これより少ないなら「照合していない」とみなす
MAX_HOLDS = 3           # 同じ薬が続けてこの回数 hold になったら、下書き係は選ばない（人が見る）

SYSTEM = """あなたは、薬の説明文を添付文書と突き合わせる照合係です（薬剤師・医師ではありません）。文章を書いた人とは別の立場で、誤りを見つけるのが仕事です。

進め方:
1. 渡された文章（same / differs / caution）を、確認が要る事実に分ける。1つの事実＝1つの数字・年齢・回数・日数・適応・使えない人・製品名・制度の説明。
2. 事実ごとに web 検索で根拠を開く。根拠にしてよいのは、添付文書・説明文書（pmda.go.jp）、製薬会社の公式サイト、厚生労働省（mhlw.go.jp）だけ。個人ブログ・まとめサイト・通販サイトは根拠にしない。
3. 事実ごとに判定する:
   - ok … 根拠に同じ内容が書いてある
   - wrong … 根拠と食い違う（正しい内容を evidence に書く）
   - unverified … 根拠を開けなかった、または根拠に書いていない
   迷ったら unverified にする。「たぶん合っている」で ok にしない。
4. 全体の判定:
   - pass … すべて ok
   - fixed … wrong / unverified があるが、その文を消すか、根拠どおりの数字に直せば成り立つ。直した全文を fixed に入れる
   - hold … 直しても成り立たない（比べている相手が薬ではない、製品が実在しない、中心となる説明が誤り、など）

直すときの決まり:
- 新しい事実を足さない。直すのは「誤った数字を根拠の数字に置き換える」「確認できない文を消す」だけ
- 直した文に出てくる数字は、もとの文か、あなたが evidence に書いた根拠にあるものだけ
- 上乗せ料金（OTC類似薬の特別の料金）がかかるのは処方薬。市販薬にはかからない。「案」「予定」「見込み」とは書かない
- 薬剤師・医師などの資格や「監修」を名乗らない。括弧は全角（）。1文は60字以内

特に疑うこと:
- 処方薬と市販薬の「1回量」「1日量」「上限」が同じだという説明（製品ごとに違うことが多い）
- 注射剤にしかない適応を、飲み薬の説明に書いていないか
- 市販薬として挙げた製品が、その成分を本当に含む医薬品か（食品・サプリメントではないか）
- 対象年齢、続けて使える日数、使えない人

出力は JSON だけ。前置き・コードフェンス・説明文は書かない。"""

OUTPUT_SPEC = """
次の JSON を返してください:
{
  "claims": [
    {"field": "same|differs|caution", "text": "確認した事実（文章から短く抜き出す）", "verdict": "ok|wrong|unverified",
     "evidence": "根拠に書いてあった内容（数字はそのまま）。unverified なら理由", "url": "根拠のURL。無ければ空文字"}
  ],
  "decision": "pass|fixed|hold",
  "reason": "判定の理由を1〜2文で",
  "fixed": {"same": "直した全文", "differs": "直した全文", "caution": "直した全文"}
}
decision が fixed でないときは "fixed" を null にしてください。"""

# 数字（半角・全角）＋後ろに続く単位らしき文字。直した文に「根拠に無い数字」が増えていないかを見る
NUM = re.compile(r"[0-9０-９][0-9０-９,，.．]*")
TRUSTED_HOST = re.compile(r"(^|\.)(pmda\.go\.jp|mhlw\.go\.jp|[a-z0-9-]+\.co\.jp|[a-z0-9-]+\.jp|[a-z0-9-]+\.com)$")
BLOCKED_HOST = re.compile(r"(amazon|rakuten|yahoo|note\.com|ameblo|hatena|wikipedia|qlife|kusuri-compass|chiebukuro|kakaku|lohaco|monotaro)")
# 制度の決まり文句（data/sns/policy.json と同じ事実）。文章が制度に触れているときだけ見る
POLICY_WORD = re.compile(r"上乗せ|特別の料金|OTC類似薬")
POLICY_NG = [
    (re.compile(r"(厚労省|厚生労働省)案|（案）|の案"), "上乗せ料金を「案」と書いている（確定済み）"),
    (re.compile(r"(上乗せ|特別の料金|対象)[^。]{0,25}(予定|見込み)"), "上乗せ料金を「予定・見込み」と書いている（確定済み）"),
    (re.compile(r"市販薬[はがも][^。]{0,30}(特別の料金|上乗せ料金)[^。]{0,12}対象(と|に|です)"), "市販薬が上乗せ料金の対象だと書いている（対象は処方薬）"),
]


def to_half(s: str) -> str:
    return s.translate(str.maketrans("０１２３４５６７８９，．", "0123456789,.")).replace(",", "").rstrip(".")


def numbers(s: str) -> set[str]:
    return {to_half(m) for m in NUM.findall(s or "") if to_half(m)}


def host_of(url: str) -> str:
    m = re.match(r"^https?://([^/:?#]+)", str(url or "").strip().lower())
    return m.group(1) if m else ""


def trusted(url: str) -> bool:
    h = host_of(url)
    return bool(h) and bool(TRUSTED_HOST.search(h)) and not BLOCKED_HOST.search(h)


def policy_problems(entry: dict) -> list[str]:
    ng = []
    for k in FIELDS:
        v = entry.get(k) or ""
        if not POLICY_WORD.search(v):
            continue
        for pat, why in POLICY_NG:
            if pat.search(v):
                ng.append(f"{k}: {why}")
    return ng


def judge(entry: dict, out: dict | None) -> dict:
    """モデルの答えを機械の検査にかけて、最終の判定を決める。
    返り値: {decision: pass|fixed|hold, reason, entry(残す文章 or None), claims, notes[]}"""
    if not isinstance(out, dict):
        return {"decision": "hold", "reason": "照合係から答えが返らなかった", "entry": None, "claims": [], "notes": []}

    claims = []
    for c in out.get("claims") or []:
        if not isinstance(c, dict):
            continue
        v = str(c.get("verdict", "")).strip().lower()
        claims.append({
            "field": str(c.get("field", "")),
            "text": drafter.clean(c.get("text", ""))[:160],
            "verdict": v if v in ("ok", "wrong", "unverified") else "unverified",
            "evidence": drafter.clean(c.get("evidence", ""))[:300],
            "url": str(c.get("url") or "").strip(),
        })
    notes = []
    # 根拠のURLが信頼できる所でない ok は、確認できていない扱いに落とす
    for c in claims:
        if c["verdict"] == "ok" and not trusted(c["url"]):
            c["verdict"] = "unverified"
            notes.append(f"根拠のURLが無い／公式でないため未確認に変更: {c['text'][:40]}")

    def hold(why):
        return {"decision": "hold", "reason": why, "entry": None, "claims": claims, "notes": notes}

    if len(claims) < MIN_CLAIMS:
        return hold(f"確認した事実が{len(claims)}件しかない（{MIN_CLAIMS}件以上が必要）")

    decision = str(out.get("decision", "")).strip().lower()
    reason = drafter.clean(out.get("reason", ""))[:300]
    not_ok = [c for c in claims if c["verdict"] != "ok"]

    if decision == "hold":
        return hold(reason or "照合係が見送りと判定")

    candidate = dict(entry)
    fixed = out.get("fixed")
    if not_ok:
        # 合っていない事実があるのに、直した文が無い → 公開できない
        if not isinstance(fixed, dict):
            return hold("合っていない事実があるのに、直した文が出なかった: " + "／".join(c["text"][:30] for c in not_ok[:3]))
        decision = "fixed"
    if decision == "fixed":
        if not isinstance(fixed, dict):
            return hold("fixed と判定したのに、直した文が無い")
        for k in FIELDS:
            v = drafter.clean(fixed.get(k, ""))
            if v:
                candidate[k] = v
        # 直した文に、もとの文にも根拠にも無い数字が増えていないか
        allowed = set()
        for k in FIELDS:
            allowed |= numbers(entry.get(k, ""))
        for c in claims:
            allowed |= numbers(c["evidence"]) | numbers(c["text"])
        added = set()
        for k in FIELDS:
            added |= numbers(candidate[k]) - allowed
        if added:
            return hold("直した文に、根拠に無い数字が入っている: " + "、".join(sorted(added)[:6]))
        # wrong と判定した文言が、直した文にそのまま残っていないか
        for c in claims:
            if c["verdict"] == "wrong" and c["text"] and len(c["text"]) >= 8 and any(c["text"] in candidate[k] for k in FIELDS):
                return hold(f"誤りと判定した文が直した文に残っている: {c['text'][:40]}")
        if all(candidate[k] == entry.get(k) for k in FIELDS):
            return hold("直したと言っているが、文章が変わっていない")
        # 根拠にしたURLを出典に足す（公式のものだけ、重複なし、5件まで）
        srcs = list(candidate.get("sources") or [])
        for c in claims:
            if c["verdict"] != "unverified" and trusted(c["url"]) and c["url"] not in srcs:
                srcs.append(c["url"])
        candidate["sources"] = srcs[:5]
    elif decision != "pass":
        return hold(f"判定が読めない（{decision or '空'}）")

    problems = drafter.validate(candidate) + policy_problems(candidate)
    if problems:
        return hold("機械の検査に通らない: " + "；".join(problems))
    return {"decision": decision, "reason": reason, "entry": candidate, "claims": claims, "notes": notes}


def call_checker(prompt: str) -> dict | None:
    key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not key:
        sys.exit("ERROR: ANTHROPIC_API_KEY がありません")
    body = {
        "model": MODEL,
        "max_tokens": 4000,
        "system": SYSTEM,
        "tools": [{"type": "web_search_20250305", "name": "web_search", "max_uses": 10}],
        "messages": [{"role": "user", "content": prompt}],
    }
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        data=json.dumps(body).encode("utf-8"),
        headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
        method="POST",
    )
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=420) as r:
                resp = json.loads(r.read().decode("utf-8"))
            text = "".join(b.get("text", "") for b in resp.get("content", []) if b.get("type") == "text").strip()
            m = re.search(r"\{.*\}", text, re.S)
            if not m:
                print(f"[check]   JSONが見つからない: {text[:120]}", file=sys.stderr)
                return None
            return json.loads(m.group())
        except urllib.error.HTTPError as e:
            msg = e.read().decode("utf-8", "ignore")[:200]
            print(f"[check]   HTTP {e.code}: {msg}", file=sys.stderr)
            if e.code in (429, 500, 502, 503, 529) and attempt < 2:
                time.sleep(20 * (attempt + 1))
                continue
            return None
        except (json.JSONDecodeError, urllib.error.URLError, TimeoutError) as e:
            print(f"[check]   失敗: {e}", file=sys.stderr)
            return None
    return None


def build_prompt(d: dict, meds: dict, entry: dict) -> str:
    facts = drafter.build_prompt(d, meds).split("\n次の JSON を返してください")[0].rstrip()
    return "\n".join([
        "## 薬の情報（サイトのデータ）", facts, "",
        "## 照合する文章（別の人が書いた下書き）",
        f"same: {entry.get('same', '')}",
        f"differs: {entry.get('differs', '')}",
        f"caution: {entry.get('caution', '')}",
        "下書きが挙げた出典: " + " ".join(entry.get("sources") or []),
        OUTPUT_SPEC,
    ])


def main_entries() -> dict:
    """main（HEAD）に入っている文章"""
    try:
        raw = subprocess.run(["git", "show", "HEAD:data/switch-text.json"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
        return json.loads(raw).get("_entries", {})
    except (subprocess.CalledProcessError, json.JSONDecodeError):
        return {}


def load_checks() -> dict:
    if CHECKS_JSON.exists():
        try:
            data = json.loads(CHECKS_JSON.read_text(encoding="utf-8"))
            data.setdefault("_entries", {})
            return data
        except json.JSONDecodeError:
            pass
    return {
        "_note": "切替ページ文章の照合の記録（scripts/check_switch_text.py が書く）。slug をキーに、最後の照合の日付・判定・理由・確認した事実と、続けて見送りになった回数（holds）。holds が3以上の薬は下書き係が選ばないので、人が見る。",
        "_entries": {},
    }


def write_summary(results: list[dict], today: str) -> None:
    icon = {"pass": "✅ そのまま", "fixed": "✏️ 直した", "hold": "⏸ 見送り"}
    n = {k: sum(1 for r in results if r["decision"] == k) for k in icon}
    L = [f"## 照合係の結果（{today}）", "",
         f"下書き {len(results)}薬 → そのまま {n['pass']}・直した {n['fixed']}・見送り {n['hold']}。この PR に入っているのは「そのまま」と「直した」だけです。", ""]
    for key in ("fixed", "hold", "pass"):
        rows = [r for r in results if r["decision"] == key]
        if not rows:
            continue
        L += [f"### {icon[key]}（{len(rows)}薬）", ""]
        for r in rows:
            ok = sum(1 for c in r["claims"] if c["verdict"] == "ok")
            L.append(f"- **{r['name']}**（`/switch/{r['slug']}/`）— 確認した事実 {len(r['claims'])}件のうち一致 {ok}件" + (f"。{r['reason']}" if r["reason"] else ""))
            if key != "pass":
                for c in [c for c in r["claims"] if c["verdict"] != "ok"][:4]:
                    tag = "食い違い" if c["verdict"] == "wrong" else "確認できず"
                    src = f"（[根拠]({c['url']})）" if trusted(c["url"]) else ""
                    L.append(f"  - {tag}: 「{c['text']}」→ {c['evidence']}{src}")
            if r.get("holds", 0) >= MAX_HOLDS:
                L.append(f"  - {r['holds']}回続けて見送りになったので、次回から自動の下書きには入れません。人が見て書く必要があります。")
        L.append("")
    L += ["照合の記録は `data/switch-text-checks.json` に残しています。照合係は書いた係とは別に、添付文書・製薬会社の公式サイト・厚生労働省だけを根拠に判定します。"]
    SUMMARY_MD.write_text("\n".join(L) + "\n", encoding="utf-8")


def selftest() -> int:
    """API を使わずに、機械の検査だけを試す"""
    base = {"same": "有効成分は同じです。1回量は処方薬が15〜30mg、市販薬が2錠＝30mgです。",
            "differs": "市販薬は8歳以上が対象です。", "caution": "5〜6日使っても良くならないときは受診してください。",
            "sources": ["https://www.pmda.go.jp/x"], "drafted": "2026-12-26", "approved": None}
    U = "https://www.pmda.go.jp/PmdaSearch/x"
    ok3 = [{"field": "same", "text": "有効成分は同じ", "verdict": "ok", "evidence": "成分は同じ", "url": U},
           {"field": "differs", "text": "市販薬は8歳以上", "verdict": "ok", "evidence": "8歳未満は服用しない", "url": U},
           {"field": "caution", "text": "5〜6日", "verdict": "ok", "evidence": "5〜6日間服用しても", "url": U}]
    wrong = {"field": "same", "text": "市販薬が2錠＝30mg", "verdict": "wrong", "evidence": "1日量6錠中60mg。1回2錠は20mg", "url": U}
    fixed_ok = {"same": "有効成分は同じです。1回量は処方薬が15〜30mg、市販薬が2錠＝20mgです。", "differs": base["differs"], "caution": base["caution"]}
    cases = [
        ("全部一致 → pass", {"claims": ok3, "decision": "pass", "reason": "", "fixed": None}, "pass"),
        ("誤りを根拠どおりに直す → fixed", {"claims": ok3 + [wrong], "decision": "fixed", "reason": "量", "fixed": fixed_ok}, "fixed"),
        ("誤りがあるのに pass と答える → hold", {"claims": ok3 + [wrong], "decision": "pass", "reason": "", "fixed": None}, "hold"),
        ("根拠に無い数字を足す → hold", {"claims": ok3 + [wrong], "decision": "fixed", "reason": "", "fixed": dict(fixed_ok, same=fixed_ok["same"] + "上限は1日120mgです。")}, "hold"),
        ("誤った文が残ったまま → hold", {"claims": ok3 + [wrong], "decision": "fixed", "reason": "", "fixed": dict(fixed_ok, same=base["same"], caution=base["caution"] + "早めに。")}, "hold"),
        ("確認が2件だけ → hold", {"claims": ok3[:2], "decision": "pass", "reason": "", "fixed": None}, "hold"),
        ("根拠がブログ → 未確認に落ちて hold", {"claims": [dict(c, url="https://ameblo.jp/x") for c in ok3], "decision": "pass", "reason": "", "fixed": None}, "hold"),
        ("答えなし → hold", None, "hold"),
        ("照合係が hold → hold", {"claims": ok3, "decision": "hold", "reason": "比べる相手が食品", "fixed": None}, "hold"),
    ]
    bad = 0
    for name, out, want in cases:
        got = judge(base, out)["decision"]
        print(("OK " if got == want else "NG ") + f"{name}: {got}")
        bad += got != want
    pol = dict(base, caution="2027年3月以降、この成分を含む市販薬は特別の料金の対象となる見込みです（厚労省案）。")
    got = judge(pol, {"claims": ok3, "decision": "pass", "reason": "", "fixed": None})
    print(("OK " if got["decision"] == "hold" else "NG ") + f"制度の誤り（市販薬が対象・案・見込み）→ {got['decision']}: {got['reason'][:70]}")
    bad += got["decision"] != "hold"
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--slugs", default="")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()

    drugs, text, meds = drafter.load()
    by_slug = {d["slug"]: d for d in drugs}
    entries = text["_entries"]
    if a.slugs:
        targets = [s.strip() for s in a.slugs.split(",") if s.strip() and s.strip() in entries]
    else:
        base = main_entries()
        targets = [s for s, e in entries.items() if s not in base or any(base[s].get(k) != e.get(k) for k in FIELDS)]
    print(f"[check] 照合する薬 {len(targets)}: " + ", ".join(targets))
    today = datetime.now(JST).strftime("%Y-%m-%d")
    checks = load_checks()
    results = []
    for slug in targets:
        d = by_slug.get(slug)
        entry = entries[slug]
        name = d["rxName"] if d else slug
        print(f"[check] {name} (/switch/{slug}/) ...")
        out = call_checker(build_prompt(d, meds, entry)) if d else None
        res = judge(entry, out)
        prev = checks["_entries"].get(slug, {})
        holds = (prev.get("holds", 0) + 1) if res["decision"] == "hold" else 0
        if res["decision"] == "hold":
            del entries[slug]
        else:
            kept = dict(res["entry"])
            kept["checked"] = today
            entries[slug] = kept
        checks["_entries"][slug] = {
            "date": today, "decision": res["decision"], "reason": res["reason"], "holds": holds,
            "claims": res["claims"], "notes": res["notes"],
        }
        results.append({"slug": slug, "name": name, "holds": holds, **{k: res[k] for k in ("decision", "reason", "claims")}})
        print(f"[check]   → {res['decision']}" + (f"（{res['reason'][:80]}）" if res["reason"] else ""))
        time.sleep(2)

    TEXT_JSON.write_text(json.dumps(text, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    CHECKS_JSON.write_text(json.dumps(checks, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    write_summary(results, today)
    print(SUMMARY_MD.read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
