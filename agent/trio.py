#!/usr/bin/env python3
"""
3つの係（集客・回遊・再訪）と司令塔。週1回。

  集客係 acquire … 来る人を増やす方法を考える
  回遊係 engage  … 来た人が、知りたいことにたどり着くまで見てもらう方法を考える
  再訪係 retain  … 一度来た人に、また来てもらう方法を考える
  司令塔         … 月間ユーザー数 100万人 を最終目標に、途中の目標を置く。
                   係の目標が届かなかったときは「なぜ届かなかったか」の仮説を書き、次の目標に渡す。
  審査係 audit   … 係でも司令塔でもない立場で、決まった目標の数字だけを見る。
                   過去8週の実績とくらべて「妥当／低すぎる／高すぎる」を言う。
                   妥当でないと言われた係は、1回だけ目標を決め直す（従わないなら理由を書く）。

1回の流れ:
  1) GA4・Search Console から数字を取る（数字は API の値から、この道具が計算する。AI には計算させない）
  2) 期限が来た目標を、数字で「達成／未達」と判定する
  3) 司令塔（AI）が、未達の目標ごとに仮説と次への教訓を書き、途中の目標（月間ユーザー数）を置く
  4) 各係（AI）が、司令塔の教訓を読んで、次の目標を1つと、そのための打ち手を1つ決める
     → 審査係（AI）が過去8週の実績とくらべて審査し、妥当でなければ係が1回だけ決め直す
  5) 検査に通ったものだけを data/agent/trio/ に記録し、Issue（ラベル trio-agent）に週報を出す

係が書き換えるのは data/agent/trio/*.json だけ。サイトのコード・薬のデータは触らない。
打ち手は「案」として出すだけで、サイトに入れるのは運営者の OK のあと（司令塔の手引きの決まり）。

使い方:
  python agent/trio.py run --dry      # 数字と案を出すだけ（記録しない・Issue も出さない）
  python agent/trio.py run            # 記録して Issue を出す
  python agent/trio.py done --goal <目標の id> [--date YYYY-MM-DD]   # 打ち手をサイトに入れた日を記録する
  python agent/trio.py validate       # 記録の形を検査する（GitHub Actions が main に入れる前に使う）
環境変数: GOOGLE_SERVICE_ACCOUNT_JSON, GA4_PROPERTY_ID, GSC_SITE_URL（任意）, ANTHROPIC_API_KEY,
          GITHUB_TOKEN, GITHUB_REPOSITORY
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys

import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import growth as g  # noqa: E402  Google の認証・取得と Claude の呼び出しは成長エージェントと同じものを使う

DIR = "data/agent/trio"
NORTH = os.path.join(DIR, "north-star.json")
OUT_DIR = "agent/out/trio"
FINAL_GOAL = 1_000_000          # 司令塔の最終目標: 月間ユーザー数（GA4 の直近28日の利用者数で数える）
LABEL = "trio-agent"
TODAY = g.TODAY
DUE_CHOICES = (7, 14, 28)
MILESTONE_DUE = (28, 56, 84)
TARGET_MAX_RATIO = 3.0          # 目標は今の3倍まで（根拠のない大きすぎる数字を止める）
KEEP_GOALS = 40                 # 記録に残す目標の数（係ごと）
HIST_WEEKS = 8                  # 審査係が見る過去の週の数
VERDICTS = ("妥当", "低すぎる", "高すぎる", "判定できない")

ROLES = {
    "acquire": {
        "ja": "集客係",
        "job": "サイトに来る人を増やす。検索（Google・Bing）、ほかのサイトや SNS からの流入、直接の訪問のどこを伸ばすかを決める。",
        "metrics": ["users_7d", "new_users_7d", "search_clicks_7d", "organic_sessions_7d", "other_sessions_7d"],
    },
    "engage": {
        "ja": "回遊係",
        "job": "来た人が、知りたいこと（薬・成分・注意）にたどり着くまで見てもらう。1ページ見ただけで帰る人を減らす。"
               "時間を引きのばすこと自体は目的にしない（迷わせて長くなるのは失敗）。",
        "metrics": ["views_per_session_7d", "engagement_rate_7d", "engaged_sec_per_session_7d"],
    },
    "retain": {
        "ja": "再訪係",
        "job": "一度来た人に、次に薬で迷ったときにまた来てもらう。覚えてもらう・保存してもらう・家族に送ってもらう仕組みを考える。",
        "metrics": ["returning_users_7d", "returning_share_7d", "direct_sessions_7d"],
    },
}

METRIC_JA = {
    "users_7d": ("7日の利用者数", "人"),
    "new_users_7d": ("7日の新しい利用者数", "人"),
    "search_clicks_7d": ("7日の Google 検索クリック（確定分）", "回"),
    "organic_sessions_7d": ("7日の検索からの訪問数（Google・Bing など）", "回"),
    "other_sessions_7d": ("7日の検索以外からの訪問数", "回"),
    "views_per_session_7d": ("1訪問あたりの閲覧ページ数（7日）", "ページ"),
    "engagement_rate_7d": ("じっくり見た訪問の割合（7日）", "%"),
    "engaged_sec_per_session_7d": ("1訪問あたりの閲覧時間（7日）", "秒"),
    "returning_users_7d": ("7日の再訪した利用者数", "人"),
    "returning_share_7d": ("利用者のうち再訪の割合（7日）", "%"),
    "direct_sessions_7d": ("7日の直接の訪問数（ブックマーク・URL 入力など）", "回"),
}
INT_METRICS = {"users_7d", "new_users_7d", "search_clicks_7d", "organic_sessions_7d", "other_sessions_7d",
               "returning_users_7d", "direct_sessions_7d"}


def log(*a) -> None:
    print("[trio]", *a, flush=True)


def role_path(role: str) -> str:
    return os.path.join(DIR, f"{role}.json")


def fmt(metric: str, v) -> str:
    if v is None:
        return "取れず"
    unit = METRIC_JA[metric][1]
    return f"{int(round(v)):,}{unit}" if metric in INT_METRICS else f"{v:.2f}{unit}" if unit == "ページ" else f"{v:.1f}{unit}"


# ───────────────────────── 数字を取る ─────────────────────────

def ga_totals(s, prop: str, a: dt.date, b: dt.date) -> dict:
    rows = g.ga4_report(s, prop, {
        "dateRanges": [{"startDate": g.d(a), "endDate": g.d(b)}],
        "metrics": [{"name": "activeUsers"}, {"name": "newUsers"}, {"name": "sessions"}, {"name": "screenPageViews"},
                    {"name": "engagedSessions"}, {"name": "userEngagementDuration"}],
    })
    return rows[0] if rows else {}


def ga_by(s, prop: str, a: dt.date, b: dt.date, dim: str, metrics: list[str], limit: int = 50) -> list[dict]:
    return g.ga4_report(s, prop, {
        "dateRanges": [{"startDate": g.d(a), "endDate": g.d(b)}],
        "dimensions": [{"name": dim}],
        "metrics": [{"name": m} for m in metrics],
        "orderBys": [{"metric": {"metricName": metrics[0]}, "desc": True}],
        "limit": limit,
    })


def window_metrics(s, prop: str, site: str, end: dt.date) -> dict:
    """end までの7日間の数字。取れなかったものは None（作らない）"""
    a = end - dt.timedelta(days=6)
    out: dict = {k: None for k in METRIC_JA}
    try:
        t = ga_totals(s, prop, a, end)
        ses = t.get("sessions") or 0
        out["users_7d"] = t.get("activeUsers")
        out["new_users_7d"] = t.get("newUsers")
        if ses:
            out["views_per_session_7d"] = round((t.get("screenPageViews") or 0) / ses, 3)
            out["engagement_rate_7d"] = round((t.get("engagedSessions") or 0) / ses * 100, 2)
            out["engaged_sec_per_session_7d"] = round((t.get("userEngagementDuration") or 0) / ses, 1)
    except Exception as e:  # noqa: BLE001
        log("GA4 合計 失敗:", e)
    try:
        ch = ga_by(s, prop, a, end, "sessionDefaultChannelGroup", ["sessions"])
        organic = sum(r["sessions"] for r in ch if "Organic Search" in r.get("sessionDefaultChannelGroup", ""))
        direct = sum(r["sessions"] for r in ch if r.get("sessionDefaultChannelGroup") == "Direct")
        total = sum(r["sessions"] for r in ch)
        out["organic_sessions_7d"] = organic
        out["direct_sessions_7d"] = direct
        out["other_sessions_7d"] = total - organic
    except Exception as e:  # noqa: BLE001
        log("GA4 経路 失敗:", e)
    try:
        nr = ga_by(s, prop, a, end, "newVsReturning", ["activeUsers"])
        ret = sum(r["activeUsers"] for r in nr if r.get("newVsReturning") == "returning")
        allu = sum(r["activeUsers"] for r in nr if r.get("newVsReturning") in ("new", "returning"))
        out["returning_users_7d"] = ret
        out["returning_share_7d"] = round(ret / allu * 100, 2) if allu else None
    except Exception as e:  # noqa: BLE001
        log("GA4 再訪 失敗:", e)
    try:
        # Search Console は2〜3日遅れて確定する。確定分だけを使うので、窓を3日うしろへずらす
        e2 = end - dt.timedelta(days=2)
        rows = g.gsc_query(s, site, e2 - dt.timedelta(days=6), e2, ["date"], data_state="final")
        out["search_clicks_7d"] = sum(r["clicks"] for r in rows) if rows else None
    except Exception as e:  # noqa: BLE001
        log("Search Console 失敗:", e)
    return out


def context(s, prop: str, site: str, end: dt.date) -> dict:
    """係に渡す材料（目標の数字とは別。どこを直すかを考えるための内訳）"""
    a = end - dt.timedelta(days=27)
    ctx: dict = {}

    def safe(name, fn):
        try:
            ctx[name] = fn()
        except Exception as e:  # noqa: BLE001
            log(f"材料 {name} 失敗:", e)
            ctx[name] = "取れず"

    safe("経路別（28日）", lambda: [
        {"経路": r["sessionDefaultChannelGroup"], "訪問": r["sessions"], "利用者": r["activeUsers"],
         "じっくり見た訪問": r["engagedSessions"]}
        for r in ga_by(s, prop, a, end, "sessionDefaultChannelGroup", ["sessions", "activeUsers", "engagedSessions"], 12)])
    safe("参照元（28日・上位）", lambda: [
        {"参照元": r["sessionSource"], "訪問": r["sessions"]}
        for r in ga_by(s, prop, a, end, "sessionSource", ["sessions"], 15)])
    safe("入口ページ（28日・上位）", lambda: [
        {"入口": r["landingPage"], "訪問": r["sessions"], "じっくり見た訪問": r["engagedSessions"],
         "閲覧": r["screenPageViews"]}
        for r in ga_by(s, prop, a, end, "landingPage", ["sessions", "engagedSessions", "screenPageViews"], 25)])
    safe("よく見られたページ（28日・上位）", lambda: [
        {"ページ": r["pagePath"], "閲覧": r["screenPageViews"], "利用者": r["activeUsers"]}
        for r in ga_by(s, prop, a, end, "pagePath", ["screenPageViews", "activeUsers"], 25)])
    safe("新規と再訪（28日）", lambda: [
        {"区分": r["newVsReturning"], "利用者": r["activeUsers"], "訪問": r["sessions"], "閲覧": r["screenPageViews"]}
        for r in ga_by(s, prop, a, end, "newVsReturning", ["activeUsers", "sessions", "screenPageViews"], 5)])
    safe("端末（28日）", lambda: [
        {"端末": r["deviceCategory"], "訪問": r["sessions"], "じっくり見た訪問": r["engagedSessions"]}
        for r in ga_by(s, prop, a, end, "deviceCategory", ["sessions", "engagedSessions"], 5)])

    def queries():
        e2 = end - dt.timedelta(days=2)
        rows = g.gsc_query(s, site, e2 - dt.timedelta(days=27), e2, ["query"], limit=400)
        rows.sort(key=lambda r: -r["impressions"])
        return [{"検索語": r["query"], "表示": r["impressions"], "クリック": r["clicks"],
                 "順位": round(r["position"], 1)} for r in rows[:40]]
    safe("検索語（28日・表示の多い順）", queries)
    return ctx


def monthly_users(s, prop: str, end: dt.date) -> int | None:
    try:
        t = ga_totals(s, prop, end - dt.timedelta(days=27), end)
        return t.get("activeUsers")
    except Exception as e:  # noqa: BLE001
        log("月間ユーザー数 失敗:", e)
        return None


# ───────────────────────── 記録 ─────────────────────────

def load_role(role: str) -> dict:
    return g.load_json(role_path(role), {"_note": f"{ROLES[role]['ja']}の目標と結果。手で消さない", "goals": []})


def load_north() -> dict:
    return g.load_json(NORTH, {"_note": "司令塔の最終目標（月間ユーザー数）と途中の目標。手で消さない",
                               "final_goal": FINAL_GOAL, "history": [], "milestones": []})


def current_goal(st: dict) -> dict | None:
    run = [x for x in st["goals"] if x.get("status") == "running"]
    return run[-1] if run else None


def judge(goal: dict, now: dict) -> dict | None:
    """期限が来た目標を数字で判定する。期限前・数字が取れないときは None"""
    if goal.get("status") != "running" or goal.get("due", "9999") > g.d(TODAY):
        return None
    v = now.get(goal["metric"])
    if v is None:
        return None
    ok = v >= goal["target"]
    goal["status"] = "achieved" if ok else "missed"
    goal["result"] = {"date": g.d(TODAY), "value": v}
    return goal


# ───────────────────────── AI への指示 ─────────────────────────

RULES = """# このサイトで必ず守ること（外れる案は出さない）
- 広告・アフィリエイト・特定商品のすすめ・順位の操作はしない（中立がこのサイトの唯一の資産）
- 不安や緊急をあおらない。偽の「残りわずか」「みんなが見ています」のような仕掛け、帰りにくくする仕掛けは使わない
- 診断・治療の指示はしない。薬の情報・注意書きを消したり省いたりしない。出典は公的な情報だけ
- 利用者は50〜70代が中心。字は大きく、選ぶものは少なく、言葉はやさしく
- メールアドレスなどの個人情報を新しく集める案は、運営者の判断が要るので「運営者への相談」として書く
- データに無いことを作らない。足りない数字があれば「まず計測を足す」を打ち手にしてよい
- 専門用語を使わない（運営者が1分で読める言葉）。「様子を見る」「引き続き監視」は書かない"""

ROLE_PROMPT = """あなたは市販薬の比較サイト「クスリノコンパス」の{ja}です。あなたはこの分野の専門家として、
自分で目標を1つ決め、その目標に向けた打ち手を1つ決めます。

# あなたの役割
{job}

{rules}

# 目標の決め方
- 目標に使える数字は次の中から1つだけ: {metric_list}
- 「今の値」は下のデータの値をそのまま使う（自分で計算し直さない）
- 目標の値は今の値より大きく、今の値の{max_ratio}倍まで。期限は {due} 日後のどれか
- 届くかどうか五分五分の高さにする。根拠は、データにある数字を使った計算式で書く
- 前の目標が未達だったときは、司令塔の「次への教訓」を必ず踏まえる。同じ打ち手を同じ形でくり返さない
- 打ち手は1つだけ。小さな修正をいくつも並べない。サイトのどのページ群をどう変えるかまで書く
- 打ち手がまだサイトに入っていない（action_done が無い）目標が続いているなら、新しい打ち手を足さず、
  同じ打ち手を「入れてもらう」ことを先にする（その場合 same_action を true に）

# 返事
JSON だけを返す（前後に文章を書かない。最初の文字は {{ ）。
{{
  "reading": "今の数字の読み。2〜3文。数字を2つ以上",
  "goal": {{
    "metric": "上の一覧のどれか1つ（英字の名前）",
    "target": 数値,
    "due_days": {due_list} のどれか,
    "why": "なぜこの数字を、この高さに置くか。計算式つきで2〜3文"
  }},
  "action": {{
    "name": "打ち手の名前（30文字以内）",
    "what": "何を変えるか。ページ群・部品の名前で具体的に。3〜5文",
    "expect": "この打ち手で目標の数字がどれだけ動く見込みか。計算式つき",
    "concerns": "正確さ・中立・高齢の方のわかりやすさで気をつける点と、その避け方",
    "brief": "作る人にそのまま渡せる依頼文。5〜10行",
    "same_action": false
  }},
  "ask": "運営者が「やる／やらない」で答えられる問いを1つ"
}}

# データ
今日: {today}
今の値（直近7日）と、その前の7日:
{metrics}

これまでの目標と結果（新しい順）:
{past}

司令塔から今週のあなたへ:
{message}

内訳（考える材料）:
{context}
"""

BOSS_PROMPT = """あなたは市販薬の比較サイト「クスリノコンパス」の司令塔です。
最終目標は、月間ユーザー数（直近28日の利用者数）{final:,}人。集客係・回遊係・再訪係の3つの係を束ねます。

{rules}

# あなたの仕事
1. 未達の目標ごとに「なぜ届かなかったか」の仮説を1つ書く。仮説はデータで確かめられる形にする。
   まず確かめること: 打ち手がサイトに入っていたか（action_done が無ければ、打ち手が効かなかったのではなく、
   入っていなかった）。入っていた日数は足りたか（検索の数字は反映に2〜3週間かかる）。
   季節・祝日・ほかの変更と重なっていないか。目標が高すぎなかったか。
2. 仮説から、次の目標に活かす教訓を1つ書く（係がそのまま使える指示の形で）。
3. 最終目標までの途中の目標（月間ユーザー数）を置く。今の値より大きく、今の値の3倍まで。
   今の値と最終目標の差を、正直に書く（届く見通しを飾らない）。
4. 今週、3つの係のうちどこがいちばん足を引っぱっているかを1つ選び、理由を数字で書く。
5. 各係への一言（今週いちばん大事にしてほしいこと）。

# 返事
JSON だけを返す（前後に文章を書かない。最初の文字は {{ ）。
{{
  "north_star": "月間ユーザー数の今の値と最終目標の差についての読み。2〜3文。数字つき",
  "milestone": {{"target": 整数, "due_days": {mdue} のどれか, "why": "この高さに置く理由。計算式つき"}},
  "bottleneck": "acquire / engage / retain のどれか",
  "bottleneck_why": "理由。数字つきで1〜2文",
  "reviews": [
    {{"role": "acquire / engage / retain", "goal_id": "未達の目標の id",
      "hypothesis": "なぜ届かなかったかの仮説。1〜2文",
      "evidence": "その仮説を支える数字、または確かめ方",
      "lesson": "次の目標に活かすこと。係への指示の形で1〜2文"}}
  ],
  "message_to": {{"acquire": "集客係への一言", "engage": "回遊係への一言", "retain": "再訪係への一言"}}
}}

# データ
今日: {today}
月間ユーザー数（直近28日）: {monthly}
これまでの月間ユーザー数: {history}
今の途中の目標: {milestone}

3つの係の今の数字（直近7日と、その前の7日）:
{metrics}

今週、期限が来て判定した目標:
{judged}

判定した未達の目標（ここに書いた id すべてに reviews を書く）: {missed_ids}

いま進行中の目標:
{running}
"""


def metrics_text(keys: list[str], now: dict, prev: dict) -> str:
    return "\n".join(f"- {k}（{METRIC_JA[k][0]}）: 今 {fmt(k, now.get(k))} ／ 前の7日 {fmt(k, prev.get(k))}" for k in keys)


def past_text(st: dict) -> str:
    rows = []
    for x in reversed(st["goals"][-6:]):
        r = x.get("result") or {}
        rv = x.get("review") or {}
        rows.append({
            "id": x["id"], "決めた日": x["set"], "期限": x["due"], "数字": x["metric"],
            "始めの値": x["baseline"], "目標": x["target"], "結果": r.get("value"),
            "状態": {"running": "進行中", "achieved": "達成", "missed": "未達", "replaced": "差し替え"}.get(x["status"], x["status"]),
            "打ち手": x["action"]["name"], "打ち手を入れた日(action_done)": x.get("action_done"),
            "司令塔の仮説": rv.get("hypothesis"), "次への教訓": rv.get("lesson"),
        })
    return json.dumps(rows, ensure_ascii=False, indent=1) if rows else "（まだ無い。今回が最初の目標）"


# ───────────────────────── 審査係（目標の数字を外から見る） ─────────────────────────

def trend_stats(metric: str, now: dict, hist: list[dict], due_days: int, baseline: float, target: float,
                unit_days: int = 7) -> dict:
    """過去の値から、この目標の高さを判定する。判定は決まった計算で出す（AI には決めさせない）。
    hist は新しい順（hist[0] が1つ前の期間）。unit_days は値の間隔（週ごとなら7、28日ごとなら28）。

    判定の決まり（k = 期限までの期間の数）:
      いつもの上下の幅 = 過去に k 期間で動いた割合（上下とも）の中ほど
      過去の最高の伸び = 過去に k 期間で伸びた割合の最高
      低すぎる … 要る伸びが「いつもの上下の幅」より小さい（何もしなくても届きうる）
      高すぎる … 要る伸びが「過去の最高の伸びの2倍」（伸びた実績が無ければ、いつもの上下の幅の2倍）を超える。
                 ただし今の値が落ちこんでいるときは、いつもの水準（過去の値の中ほど）までは妥当とする
      妥当     … その間
      判定できない … 過去の値が4つ未満
    """
    unit = "週" if unit_days == 7 else f"{unit_days}日"
    past = [h.get(metric) for h in reversed(hist)]
    past = [v for v in past if v is not None]
    vals = past + [now.get(metric)]
    k = max(1, due_days // unit_days)
    moves = [(vals[i + k] / vals[i] - 1) * 100 for i in range(len(vals) - k) if vals[i]]
    need = (target / baseline - 1) * 100 if baseline else None
    st: dict = {"値の間隔": f"{unit}ごと", "過去の値（古い順、最後が今）": vals,
                "過去の最高": max(past) if past else None, "過去の最低": min(past) if past else None,
                "期限までの期間": f"{unit} × {k}", "この目標に要る伸び(%)": round(need, 1) if need is not None else None,
                "気づき": []}
    if len(past) < 4 or not moves or need is None:
        st["判定"] = "判定できない"
        st["気づき"].append(f"過去の値が {len(past)} 個しか無く、くらべられない")
        return st
    noise = sorted(abs(m) for m in moves)[len(moves) // 2]
    best = max(moves)
    # 上の線は最低でも +10%（過去がほとんど動いていないときに、どんな目標も「高すぎる」にならないように）
    ceil_pct = min(max(best * 2, noise * 2, 10.0) if best > 0 else max(noise * 2, 10.0), (TARGET_MAX_RATIO - 1) * 100)
    lo, hi = baseline * (1 + noise / 100), baseline * (1 + ceil_pct / 100)
    usual = sorted(past)[len(past) // 2]
    if usual > hi:
        # 今の値がいつもより落ちこんでいるとき、いつもの水準（過去の値の中ほど）に戻すところまでは妥当とする
        hi = min(usual, baseline * TARGET_MAX_RATIO)
        st["気づき"].append(f"今の値は、過去の値の中ほど {usual} より低い（落ちこみ中）")
    lo = min(lo, hi)   # 伸びが大きい時期は、下の線が上限（今の3倍）を超えることがある。そのときは上限にそろえる
    st.update({
        "いつもの上下の幅（期限までの期間で動く割合の中ほど, %）": round(noise, 1),
        "過去の最高の伸び（期限までの期間, %）": round(best, 1),
        "妥当な幅（下）": round(lo, 2), "妥当な幅（上）": round(hi, 2),
    })
    # 人数・回数のような整数の数字は、線を整数にそろえてからくらべる（520 と 520.86 で「低すぎる」にならないように）
    whole = isinstance(baseline, int) and not isinstance(baseline, bool)
    lo_c, hi_c = (int(lo), int(hi) + 1) if whole else (round(lo, 2), round(hi, 2))
    st["判定"] = "低すぎる" if target < lo_c else "高すぎる" if target > hi_c else "妥当"
    st["妥当と見る値"] = round((lo + hi) / 2, 2)
    if target <= max(past):
        st["気づき"].append(f"目標 {target} は過去の最高 {max(past)} 以下（落ちこんだ分を取り戻す目標）")
    return st


AUDIT_PROMPT = """あなたは市販薬の比較サイト「クスリノコンパス」の審査係です。
集客係・回遊係・再訪係・司令塔のどれでもありません。目標を決めた本人の言い分をうのみにせず、
過去の実績の数字だけを根拠に、目標の高さを読む人に説明します。

# 決まり
- 判定（妥当／低すぎる／高すぎる／判定できない）は、道具が過去の実績から決まった計算で出したものです。
  あなたは判定を変えません。なぜその判定になるのかを、材料の数字を使って、やさしい言葉で説明します
- 低すぎる = 要る伸びが、いつもの上下の幅より小さい（何もしなくても届きうる）
- 高すぎる = 要る伸びが、過去の最高の伸びの2倍を超える（届かなかったとき、理由が学べない）
- 打ち手の良し悪しは見ません。打ち手がまだサイトに入っていないことは、判定の理由にしません（注意に書くのはよい）
- 年末年始など、直近の値がいつもと違うと読めるときは、注意に1文で書く
- 数字は下の「材料」にあるものだけを使う。自分で計算し直さない。専門用語を使わない

# 返事
JSON だけを返す（前後に文章を書かない。最初の文字は {{ ）。
{{
  "reason": "その判定になる理由。材料の数字を2つ以上使って2文以内",
  "note": "目標を読む人への注意を1文（無ければ空文字）"
}}

# 審査する目標
{goal}

# 材料（道具が計算した値。判定もここにある）
{stats}
"""


def check_audit(out: object) -> list[str]:
    if not isinstance(out, dict):
        return ["返事が JSON のかたまりでない"]
    return [] if str(out.get("reason", "")).strip() else ["reason が空"]


def audit(label: str, metric_ja: str, baseline: float, target: float, due_days: int, why: str, stats: dict) -> dict:
    """判定は stats（決まった計算）のもの。AI には説明だけを書かせる。AI が答えなくても判定は残る"""
    goal = {"だれの目標": label, "数字": metric_ja, "今の値": baseline, "目標": target, "期限（日後）": due_days,
            "決めた本人の理由": why}
    out, errs = ask(AUDIT_PROMPT.format(goal=json.dumps(goal, ensure_ascii=False, indent=1),
                                        stats=json.dumps(stats, ensure_ascii=False, indent=1)),
                    check_audit, max_tokens=800)
    if out is None:
        log(f"審査係の説明が検査に通りませんでした（{label}）:", errs)
    return {"by": "審査係", "verdict": stats["判定"],
            "reason": str((out or {}).get("reason", "")).strip() or "（説明は今週ありません。判定は計算で出ています）",
            "note": str((out or {}).get("note", "")).strip(),
            "suggest_target": stats.get("妥当と見る値"), "low": stats.get("妥当な幅（下）"), "high": stats.get("妥当な幅（上）"),
            "need_pct": stats.get("この目標に要る伸び(%)"), "flags": stats.get("気づき", [])}


# ───────────────────────── 検査 ─────────────────────────

def check_goal(role: str, out: object, now: dict) -> list[str]:
    errs: list[str] = []
    if not isinstance(out, dict):
        return ["返事が JSON のかたまりでない"]
    gl, ac = out.get("goal"), out.get("action")
    if not isinstance(gl, dict) or not isinstance(ac, dict):
        return ["goal か action が無い"]
    m = gl.get("metric")
    if m not in ROLES[role]["metrics"]:
        errs.append(f"目標の数字 {m!r} はこの係の一覧に無い")
        return errs
    base = now.get(m)
    if base is None:
        errs.append(f"{m} の今の値が取れていないので目標にできない")
        return errs
    t = gl.get("target")
    if not isinstance(t, (int, float)) or isinstance(t, bool):
        errs.append("目標の値が数値でない")
    else:
        if t <= base:
            errs.append(f"目標 {t} が今の値 {base} 以下")
        if base > 0 and t > base * TARGET_MAX_RATIO:
            errs.append(f"目標 {t} が今の値 {base} の{TARGET_MAX_RATIO}倍を超えている")
    if gl.get("due_days") not in DUE_CHOICES:
        errs.append(f"期限が {DUE_CHOICES} のどれでもない")
    for k in ("why",):
        if not str(gl.get(k, "")).strip():
            errs.append(f"goal.{k} が空")
    for k in ("name", "what", "expect", "concerns", "brief"):
        if not str(ac.get(k, "")).strip():
            errs.append(f"action.{k} が空")
    if len(str(ac.get("name", ""))) > 40:
        errs.append("打ち手の名前が長い（40文字まで）")
    text = json.dumps(out, ensure_ascii=False)
    for w in ("アフィリエイト", "ランキング", "今すぐ確認", "残りわずか", "様子を見る", "引き続き監視"):
        if w in text:
            errs.append(f"使わない言葉・案が入っている: {w}")
    return errs


def check_boss(out: object, monthly: int | None, missed_ids: list[tuple[str, str]]) -> list[str]:
    errs: list[str] = []
    if not isinstance(out, dict):
        return ["返事が JSON のかたまりでない"]
    ms = out.get("milestone")
    if not isinstance(ms, dict) or not isinstance(ms.get("target"), int) or isinstance(ms.get("target"), bool):
        errs.append("途中の目標の値が整数でない")
    elif monthly is not None:
        if ms["target"] <= monthly:
            errs.append(f"途中の目標 {ms['target']} が今の月間ユーザー数 {monthly} 以下")
        if ms["target"] > min(FINAL_GOAL, max(monthly, 1) * 3):
            errs.append(f"途中の目標 {ms['target']} が高すぎる（今の3倍まで、最終目標 {FINAL_GOAL:,} まで）")
    if isinstance(ms, dict) and ms.get("due_days") not in MILESTONE_DUE:
        errs.append(f"途中の目標の期限が {MILESTONE_DUE} のどれでもない")
    if out.get("bottleneck") not in ROLES:
        errs.append("bottleneck が acquire / engage / retain のどれでもない")
    got = {(r.get("role"), r.get("goal_id")) for r in out.get("reviews") or [] if isinstance(r, dict)}
    for pair in missed_ids:
        if pair not in got:
            errs.append(f"未達の目標 {pair[0]}:{pair[1]} の仮説が無い")
    for r in out.get("reviews") or []:
        for k in ("hypothesis", "evidence", "lesson"):
            if not str((r or {}).get(k, "")).strip():
                errs.append(f"reviews の {k} が空")
    mt = out.get("message_to")
    if not isinstance(mt, dict) or any(not str(mt.get(r, "")).strip() for r in ROLES):
        errs.append("3つの係への一言がそろっていない")
    return errs


def ask(prompt: str, check, tries: int = 2, max_tokens: int = 3500):
    """AI に聞き、検査に通るまで（最大 tries 回）やり直す。通らなければ (None, 理由)"""
    errs: list[str] = ["返事が無い"]
    extra = ""
    for _ in range(tries):
        out = g.parse_json_block(g.call_claude(prompt + extra, max_tokens=max_tokens))
        errs = check(out)
        if not errs:
            return out, []
        extra = "\n\n# 前の返事は次の理由で使えませんでした。直して、JSON だけを返してください\n- " + "\n- ".join(errs)
    return None, errs


# ───────────────────────── 本体 ─────────────────────────

def run(dry: bool) -> int:
    try:
        s, _ = g.google_session()
        prop = os.environ.get("GA4_PROPERTY_ID", "").strip()
        if not prop:
            raise g.SetupError("Secrets に GA4_PROPERTY_ID がありません")
        site = g.gsc_site(s)
    except g.SetupError as e:
        log("準備ができていません:", e)
        return 1

    end = TODAY - dt.timedelta(days=1)
    now = window_metrics(s, prop, site, end)
    # 審査係が使う過去の週ごとの値（新しい順。hist[0] が前の7日）
    hist = [window_metrics(s, prop, site, end - dt.timedelta(days=7 * i)) for i in range(1, HIST_WEEKS + 1)]
    prev = hist[0]
    monthly_hist = [monthly_users(s, prop, end - dt.timedelta(days=28 * i)) for i in range(1, 7)]
    ctx = context(s, prop, site, end)
    monthly = monthly_users(s, prop, end)
    log("今の値:", json.dumps(now, ensure_ascii=False))
    log("月間ユーザー数（28日）:", monthly)

    states = {r: load_role(r) for r in ROLES}
    north = load_north()

    # 2) 期限が来た目標を判定
    judged: list[tuple[str, dict]] = []
    for r, st in states.items():
        cur = current_goal(st)
        if cur and judge(cur, now):
            judged.append((r, cur))
    missed = [(r, x) for r, x in judged if x["status"] == "missed"]

    # 3) 司令塔
    ms_now = north["milestones"][-1] if north["milestones"] else None
    boss_prompt = BOSS_PROMPT.format(
        final=FINAL_GOAL, rules=RULES, mdue=" / ".join(map(str, MILESTONE_DUE)), today=g.d(TODAY),
        monthly="取れず" if monthly is None else f"{monthly:,}人",
        history=json.dumps(north["history"][-8:], ensure_ascii=False) or "（まだ無い）",
        milestone=json.dumps(ms_now, ensure_ascii=False) if ms_now else "（まだ無い。今回が最初）",
        metrics="\n".join(f"## {ROLES[r]['ja']}\n{metrics_text(ROLES[r]['metrics'], now, prev)}" for r in ROLES),
        judged=json.dumps([{"係": ROLES[r]["ja"], "role": r, "id": x["id"], "数字": x["metric"], "始めの値": x["baseline"],
                            "目標": x["target"], "結果": x["result"]["value"], "状態": x["status"],
                            "決めた日": x["set"], "打ち手": x["action"]["name"], "打ち手の中身": x["action"]["what"],
                            "打ち手を入れた日(action_done)": x.get("action_done")} for r, x in judged],
                          ensure_ascii=False, indent=1) or "（なし）",
        missed_ids=json.dumps([[r, x["id"]] for r, x in missed], ensure_ascii=False),
        running=json.dumps([{"係": ROLES[r]["ja"], "id": c["id"], "数字": c["metric"], "目標": c["target"], "期限": c["due"],
                             "打ち手": c["action"]["name"], "打ち手を入れた日(action_done)": c.get("action_done")}
                            for r, st in states.items() if (c := current_goal(st))], ensure_ascii=False, indent=1) or "（なし）",
    )
    boss, boss_errs = ask(boss_prompt, lambda o: check_boss(o, monthly, [(r, x["id"]) for r, x in missed]))
    if boss is None:
        log("司令塔の返事が検査に通りませんでした:", boss_errs)

    if boss:
        for rv in boss.get("reviews") or []:
            for r, x in missed:
                if rv.get("role") == r and rv.get("goal_id") == x["id"]:
                    x["review"] = {"by": "司令塔", "date": g.d(TODAY), "hypothesis": rv["hypothesis"].strip(),
                                   "evidence": rv["evidence"].strip(), "lesson": rv["lesson"].strip()}
    if monthly is not None:
        north["history"] = [h for h in north["history"] if h.get("date") != g.d(TODAY)]
        north["history"].append({"date": g.d(TODAY), "monthly_users": monthly})
        north["history"] = north["history"][-60:]
        if boss:
            due_reached = (not ms_now) or ms_now.get("due", "") <= g.d(TODAY) or monthly >= ms_now.get("target", 0)
            if due_reached:
                if ms_now:
                    ms_now["result"] = {"date": g.d(TODAY), "value": monthly,
                                        "status": "achieved" if monthly >= ms_now["target"] else "missed"}
                bm = boss["milestone"]
                mstats = trend_stats("m", {"m": monthly}, [{"m": v} for v in monthly_hist], bm["due_days"], monthly,
                                     bm["target"], unit_days=28)
                ma = audit("司令塔（途中の目標）", "月間ユーザー数（直近28日）", monthly, bm["target"], bm["due_days"],
                           str(bm.get("why", "")), mstats)
                north["milestones"].append({
                    "set": g.d(TODAY), "baseline": monthly, "target": bm["target"],
                    "due": g.d(TODAY + dt.timedelta(days=bm["due_days"])),
                    "why": str(bm.get("why", "")).strip(), **({"audit": ma} if ma else {})})
                north["milestones"] = north["milestones"][-24:]

    # 4) 各係が次の目標を決める（進行中の目標が残っている係は、そのまま続ける）
    reports: dict[str, dict] = {}
    for r, st in states.items():
        cur = current_goal(st)
        if cur:
            reports[r] = {"kept": cur}
            continue
        prompt = ROLE_PROMPT.format(
            ja=ROLES[r]["ja"], job=ROLES[r]["job"], rules=RULES,
            metric_list="、".join(f"{k}（{METRIC_JA[k][0]}）" for k in ROLES[r]["metrics"]),
            max_ratio=int(TARGET_MAX_RATIO), due=" / ".join(map(str, DUE_CHOICES)), due_list=" / ".join(map(str, DUE_CHOICES)),
            today=g.d(TODAY), metrics=metrics_text(ROLES[r]["metrics"], now, prev), past=past_text(st),
            message=(boss or {}).get("message_to", {}).get(r, "（今週は司令塔の一言なし）"),
            context=json.dumps(ctx, ensure_ascii=False, indent=1),
        )
        out, errs = ask(prompt, lambda o, r=r: check_goal(r, o, now), max_tokens=4000)
        if out is None:
            log(f"{ROLES[r]['ja']}の返事が検査に通りませんでした:", errs)
            reports[r] = {"failed": errs}
            continue

        def audit_goal(o: dict) -> dict:
            m = o["goal"]["metric"]
            st_ = trend_stats(m, now, hist, o["goal"]["due_days"], now[m], o["goal"]["target"])
            return audit(ROLES[r]["ja"], METRIC_JA[m][0], now[m], o["goal"]["target"], o["goal"]["due_days"],
                         str(o["goal"].get("why", "")), st_)

        au = audit_goal(out)
        first = None
        if au["verdict"] in ("低すぎる", "高すぎる"):
            # 妥当でないと言われたら、1回だけ決め直す。従わないなら why に理由を書かせる
            first = {"metric": out["goal"]["metric"], "target": out["goal"]["target"], "due_days": out["goal"]["due_days"],
                     "audit": au}
            again = prompt + (
                "\n\n# 審査係の意見（あなたとは別の立場で、過去の実績の数字だけを見ている）\n"
                f"あなたが決めた目標（{out['goal']['metric']} を {out['goal']['target']}、{out['goal']['due_days']}日後）は"
                f"「{au['verdict']}」と判定されました。\n理由: {au['reason']}\n"
                f"過去の実績からみた妥当な幅: {au['low']} 〜 {au['high']}（同じ数字・同じ期限のとき）\n"
                "この判定を受けて、目標を決め直してください。幅の外に置くなら、goal.why にその理由を数字で書くこと。")
            out2, errs2 = ask(again, lambda o, r=r: check_goal(r, o, now), max_tokens=4000)
            if out2 is not None:
                out = out2
                au = audit_goal(out)
            else:
                log(f"{ROLES[r]['ja']}の決め直しが検査に通らず、最初の目標を使います:", errs2)
        gl, ac = out["goal"], out["action"]
        n = 1 + sum(1 for x in st["goals"] if x["id"].startswith(g.d(TODAY)))
        goal = {
            "id": f"{g.d(TODAY)}-{r}-{n}", "set": g.d(TODAY),
            "due": g.d(TODAY + dt.timedelta(days=gl["due_days"])),
            "metric": gl["metric"], "baseline": now[gl["metric"]],
            "target": int(round(gl["target"])) if gl["metric"] in INT_METRICS else round(float(gl["target"]), 2),
            "why": str(gl["why"]).strip(), "reading": str(out.get("reading", "")).strip(),
            "action": {k: str(ac.get(k, "")).strip() for k in ("name", "what", "expect", "concerns", "brief")},
            "ask": str(out.get("ask", "")).strip(), "status": "running",
        }
        if au:
            goal["audit"] = au
        if first:
            goal["first_try"] = first
        # 打ち手を入れてもらう前に期限が来た目標を「同じ打ち手で続ける」とき、入れた日を引きつぐ
        last = st["goals"][-1] if st["goals"] else None
        if ac.get("same_action") is True and last and last.get("action_done"):
            goal["action_done"] = last["action_done"]
        st["goals"].append(goal)
        st["goals"] = st["goals"][-KEEP_GOALS:]
        reports[r] = {"new": goal}

    body = render(now, prev, monthly, north, boss, boss_errs, judged, reports, dry)
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, "report.md"), "w", encoding="utf-8") as f:
        f.write(body)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(body + "\n")
    print(body)

    if dry:
        log("試し実行なので、記録せず Issue も出しません")
        return 0
    for r, st in states.items():
        g.save_json(role_path(r), st)
    g.save_json(NORTH, north)
    post_issue(f"3つの係の週報 {g.d(TODAY)}（集客・回遊・再訪）", body)
    return 0


def render(now, prev, monthly, north, boss, boss_errs, judged, reports, dry) -> str:
    L: list[str] = []
    if dry:
        L.append("> 試し実行です。記録していません。\n")
    L.append("## 司令塔")
    ms = north["milestones"][-1] if north["milestones"] else None
    mu = "取れず" if monthly is None else f"{monthly:,}人"
    gap = "" if monthly is None else f"（最終目標 {FINAL_GOAL:,}人の {monthly / FINAL_GOAL * 100:.2f}%）"
    L.append(f"- 月間ユーザー数（直近28日）: **{mu}** {gap}")
    if ms:
        L.append(f"- 途中の目標: **{ms['target']:,}人**（{ms['due']} まで。決めた日 {ms['set']}、そのとき {ms['baseline']:,}人）")
        if ms.get("why"):
            L.append(f"  - 理由: {ms['why']}")
        if ms.get("audit"):
            ma = ms["audit"]
            L.append(f"  - 審査係: **{ma['verdict']}** — {ma['reason']}"
                     + (f"（過去の実績からみた妥当な幅: {ma['low']:,.0f}〜{ma['high']:,.0f}人）" if ma.get("low") else "")
                     + (f" {ma['note']}" if ma.get("note") else ""))
    if boss:
        L.append(f"- 読み: {boss.get('north_star', '')}")
        L.append(f"- 今週いちばん足を引っぱっている係: **{ROLES[boss['bottleneck']]['ja']}** — {boss.get('bottleneck_why', '')}")
    else:
        L.append(f"- 司令塔の読みは今週ありません（検査に通らず: {'／'.join(boss_errs)}）")
    if judged:
        L.append("\n### 今週判定した目標")
        for r, x in judged:
            mark = "達成" if x["status"] == "achieved" else "未達"
            L.append(f"- **{ROLES[r]['ja']}**「{x['action']['name']}」: {METRIC_JA[x['metric']][0]} "
                     f"{fmt(x['metric'], x['baseline'])} → {fmt(x['metric'], x['result']['value'])}"
                     f"（目標 {fmt(x['metric'], x['target'])}）→ **{mark}**")
            if not x.get("action_done"):
                L.append("  - 打ち手はサイトに入っていません（入れた日の記録なし）")
            rv = x.get("review")
            if rv:
                L.append(f"  - なぜ届かなかったか（仮説）: {rv['hypothesis']}")
                L.append(f"  - 根拠・確かめ方: {rv['evidence']}")
                L.append(f"  - 次に活かすこと: {rv['lesson']}")
    for r in ROLES:
        rep = reports.get(r, {})
        L.append(f"\n## {ROLES[r]['ja']}")
        for k in ROLES[r]["metrics"]:
            L.append(f"- {METRIC_JA[k][0]}: {fmt(k, now.get(k))}（前の7日 {fmt(k, prev.get(k))}）")
        if boss:
            L.append(f"- 司令塔から: {boss['message_to'][r]}")
        if "failed" in rep:
            L.append(f"\n**今週は目標を決められませんでした**（検査に通らず: {'／'.join(rep['failed'])}）")
            continue
        x = rep.get("new") or rep.get("kept")
        if not x:
            continue
        head = "新しい目標" if "new" in rep else "進行中の目標（続き）"
        L.append(f"\n**{head}**: {METRIC_JA[x['metric']][0]} を {fmt(x['metric'], x['baseline'])} → "
                 f"**{fmt(x['metric'], x['target'])}**（{x['due']} まで）")
        au = x.get("audit")
        if au:
            L.append(f"- 審査係: **{au['verdict']}** — {au['reason']}" + (f" {au['note']}" if au.get("note") else ""))
            ft = x.get("first_try")
            if ft:
                L.append(f"  - 最初に決めた目標は {fmt(ft['metric'], ft['target'])}（{ft['due_days']}日後）で、"
                         f"審査係に「{ft['audit']['verdict']}」と言われて決め直しました")
            if au.get("low") is not None:
                L.append(f"  - 過去の実績からみた妥当な幅: {fmt(x['metric'], au['low'])} 〜 {fmt(x['metric'], au['high'])}"
                         f"（この目標に要る伸び {au['need_pct']}%）")
        else:
            L.append("- 審査係: 今週は審査できませんでした")
        if "new" in rep:
            if x.get("reading"):
                L.append(f"- 今の読み: {x['reading']}")
            L.append(f"- 理由: {x['why']}")
        a = x["action"]
        done = f"サイトに入れた日 {x['action_done']}" if x.get("action_done") else "まだサイトに入っていません（運営者の OK 待ち）"
        L.append(f"- 打ち手: **{a['name']}** — {done}")
        if "new" in rep:
            L.append(f"  - 何を変えるか: {a['what']}")
            L.append(f"  - 見込み: {a['expect']}")
            L.append(f"  - 気をつける点: {a['concerns']}")
            if x.get("ask"):
                L.append(f"- **→ {x['ask']}**")
            L.append(f"\n<details><summary>作る人への依頼文（目標の id: {x['id']}）</summary>\n\n{a['brief']}\n\n</details>")
    L.append("\n---\n打ち手をサイトに入れたら、Actions →「Trio agent」→ mode=`done` に目標の id を入れて動かすと、"
             "入れた日が記録されます（未達のとき、司令塔が「入っていなかった」と「効かなかった」を見分けるため）。")
    return "\n".join(L)


def post_issue(title: str, body: str) -> None:
    token, repo = os.environ.get("GITHUB_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    if not token or not repo:
        log("GITHUB_TOKEN / GITHUB_REPOSITORY が無いので Issue は出しません")
        return
    h = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    try:
        requests.post(f"https://api.github.com/repos/{repo}/labels", headers=h, timeout=30,
                      json={"name": LABEL, "color": "0b5cab", "description": "集客・回遊・再訪の3つの係の週報"})
        r = requests.post(f"https://api.github.com/repos/{repo}/issues", headers=h, timeout=60,
                          json={"title": title, "body": body, "labels": [LABEL]})
        r.raise_for_status()
        log("Issue:", r.json().get("html_url"))
    except Exception as e:  # noqa: BLE001
        log("Issue 失敗:", e)


def done(goal_id: str, date: str) -> int:
    date = date or g.d(TODAY)
    try:
        dt.date.fromisoformat(date)
    except ValueError:
        log("日付は YYYY-MM-DD で")
        return 1
    for r in ROLES:
        st = load_role(r)
        for x in st["goals"]:
            if x["id"] == goal_id:
                x["action_done"] = date
                g.save_json(role_path(r), st)
                log(f"{ROLES[r]['ja']}の目標 {goal_id} の打ち手を入れた日を {date} と記録しました")
                return 0
    log(f"目標の id {goal_id!r} が見つかりません")
    return 1


def validate() -> int:
    errs: list[str] = []
    for r in ROLES:
        st = g.load_json(role_path(r), None)
        if st is None:
            continue
        ids = set()
        for x in st.get("goals", []):
            where = f"{r}:{x.get('id')}"
            for k in ("id", "set", "due", "metric", "baseline", "target", "action", "status"):
                if k not in x:
                    errs.append(f"{where}: {k} が無い")
            if x.get("id") in ids:
                errs.append(f"{where}: id が重なっている")
            ids.add(x.get("id"))
            if x.get("metric") not in ROLES[r]["metrics"]:
                errs.append(f"{where}: 数字 {x.get('metric')!r} はこの係の一覧に無い")
            if x.get("status") not in ("running", "achieved", "missed", "replaced"):
                errs.append(f"{where}: 状態 {x.get('status')!r} が不正")
            if isinstance(x.get("target"), (int, float)) and isinstance(x.get("baseline"), (int, float)) \
                    and x["target"] <= x["baseline"]:
                errs.append(f"{where}: 目標が始めの値以下")
        if sum(1 for x in st.get("goals", []) if x.get("status") == "running") > 1:
            errs.append(f"{r}: 進行中の目標が2つ以上ある")
    n = g.load_json(NORTH, None)
    if n is not None:
        if n.get("final_goal") != FINAL_GOAL:
            errs.append(f"最終目標が {FINAL_GOAL:,} でない")
        for m in n.get("milestones", []):
            if not isinstance(m.get("target"), int) or m["target"] > FINAL_GOAL:
                errs.append(f"途中の目標 {m.get('target')!r} が不正")
    if errs:
        print("不合格:\n- " + "\n- ".join(errs))
        return 1
    print("合格")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run")
    p.add_argument("--dry", action="store_true")
    p = sub.add_parser("done")
    p.add_argument("--goal", required=True)
    p.add_argument("--date", default="")
    sub.add_parser("validate")
    a = ap.parse_args()
    if a.cmd == "run":
        return run(a.dry)
    if a.cmd == "done":
        return done(a.goal, a.date)
    return validate()


if __name__ == "__main__":
    sys.exit(main())
