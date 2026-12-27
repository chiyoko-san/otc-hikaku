#!/usr/bin/env python3
"""
毎日の数字係。

GA4（利用者数・訪問数・閲覧数）と Search Console（検索クリック・表示回数・順位）の日ごとの数字を取り、
GitHub の Issue「毎日の数字（自動更新）」の本文を書き換える。朝の報告係がこの Issue を読む。

  - サイトのファイルは書き換えない（コミットしない＝本番の作り直しが走らない）
  - 数字は API が返した値をそのまま載せる。合計と前との差だけをここで計算する
  - GA4 の昨日の数字は速報（あとで少し増えることがある）。Search Console は2〜3日遅れて確定する

使い方:
  python agent/daily_metrics.py --dry     # 取って表示するだけ
  python agent/daily_metrics.py           # Issue を書き換える（無ければ作る）
環境変数: GOOGLE_SERVICE_ACCOUNT_JSON, GA4_PROPERTY_ID, GSC_SITE_URL（任意）, GITHUB_TOKEN, GITHUB_REPOSITORY
"""
import argparse
import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import growth as g  # noqa: E402  Google の認証と取得は成長エージェントと同じものを使う

TITLE = "毎日の数字（自動更新）"
LABEL = "daily-metrics"
DAYS = 28
WEEK = ["月", "火", "水", "木", "金", "土", "日"]


def day_label(x: dt.date) -> str:
    return f"{x.month}/{x.day}（{WEEK[x.weekday()]}）"


def fetch(s, prop: str, site: str, today: dt.date):
    start, end = today - dt.timedelta(days=DAYS), today - dt.timedelta(days=1)
    ga = g.ga4_report(s, prop, {
        "dateRanges": [{"startDate": g.d(start), "endDate": g.d(end)}],
        "dimensions": [{"name": "date"}],
        "metrics": [{"name": "activeUsers"}, {"name": "sessions"}, {"name": "screenPageViews"}],
        "limit": 100,
    })
    ga_by = {dt.datetime.strptime(r["date"], "%Y%m%d").date(): r for r in ga}
    top = g.ga4_report(s, prop, {
        "dateRanges": [{"startDate": g.d(end), "endDate": g.d(end)}],
        "dimensions": [{"name": "pagePath"}],
        "metrics": [{"name": "screenPageViews"}],
        "orderBys": [{"metric": {"metricName": "screenPageViews"}, "desc": True}],
        "limit": 5,
    })
    sc = g.gsc_query(s, site, start, end, ["date"], data_state="final")
    sc_by = {dt.date.fromisoformat(r["date"]): r for r in sc}
    days = [start + dt.timedelta(days=i) for i in range(DAYS)]
    return days, ga_by, sc_by, top


def total(rows, key):
    vals = [r[key] for r in rows if r is not None]
    return sum(vals) if vals else None


def arrow(now, prev):
    if now is None or prev is None:
        return "取れず"
    diff = now - prev
    sign = "+" if diff > 0 else ""
    pct = f"（{sign}{diff / prev * 100:.0f}%）" if prev else ""
    return f"{prev:,.0f} → {now:,.0f}{pct}"


def build(days, ga_by, sc_by, top, today: dt.date) -> str:
    y = days[-1]
    ga_y, ga_p, ga_w = ga_by.get(y), ga_by.get(y - dt.timedelta(days=1)), ga_by.get(y - dt.timedelta(days=7))
    sc_days = sorted(sc_by)
    sc_last = sc_days[-1] if sc_days else None
    L = [f"朝の報告係が読むための数字です。毎日1回、自動で書き換わります（最終更新: {dt.datetime.now(g.JST).strftime('%Y-%m-%d %H:%M')} JST）。",
         "数字は Google アナリティクス（GA4）と Search Console が返した値そのままです。", ""]

    L += [f"## 昨日 {day_label(y)}（GA4・速報。あとで少し増えることがあります）", ""]
    if ga_y:
        for name, key in (("利用者数", "activeUsers"), ("訪問数", "sessions"), ("閲覧数（PV）", "screenPageViews")):
            L.append(f"- {name}: **{ga_y[key]:,}**　前日 {arrow(ga_y[key], ga_p[key] if ga_p else None)}　先週の同じ曜日 {arrow(ga_y[key], ga_w[key] if ga_w else None)}")
    else:
        L.append("- 昨日の数字は取れず（GA4 にまだ入っていません）")
    L.append("")

    def week(by, key, end):
        cur = [by.get(end - dt.timedelta(days=i)) for i in range(7)]
        prev = [by.get(end - dt.timedelta(days=i)) for i in range(7, 14)]
        if any(r is None for r in cur) or any(r is None for r in prev):
            return None, None
        return total(cur, key), total(prev, key)

    L += [f"## 直近7日（{day_label(y - dt.timedelta(days=6))}〜{day_label(y)}）と、その前の7日", ""]
    for name, key in (("利用者数（日ごとの合計。同じ人が別の日に来ると重ねて数えます）", "activeUsers"), ("訪問数", "sessions"), ("閲覧数（PV）", "screenPageViews")):
        cur, prev = week(ga_by, key, y)
        L.append(f"- {name}: {arrow(cur, prev)}")
    L.append("")

    L += ["## 検索（Search Console・確定した日まで）", ""]
    if sc_last:
        r = sc_by[sc_last]
        L.append(f"- いちばん新しい確定日: {day_label(sc_last)}　クリック **{r['clicks']:,.0f}**・表示 {r['impressions']:,.0f}回・クリック率 {r['ctr'] * 100:.1f}%・平均順位 {r['position']:.1f}位")
        cur, prev = week(sc_by, "clicks", sc_last)
        L.append(f"- 確定日までの7日のクリック: {arrow(cur, prev)}")
        cur, prev = week(sc_by, "impressions", sc_last)
        L.append(f"- 確定日までの7日の表示回数: {arrow(cur, prev)}")
    else:
        L.append("- 検索の数字は取れず")
    L.append("")

    L += [f"## 昨日よく見られたページ（{day_label(y)}・上位5）", ""]
    L += [f"- {r['pagePath']}　{r['screenPageViews']:,}回" for r in top] or ["- 取れず"]
    L.append("")

    L += ["## 日ごとの数字（直近14日）", "", "| 日付 | 利用者数 | 訪問数 | 閲覧数 | 検索クリック | 検索の表示 | 平均順位 |", "|---|---|---|---|---|---|---|"]
    for x in reversed(days[-14:]):
        a, b = ga_by.get(x), sc_by.get(x)
        L.append("| " + " | ".join([
            day_label(x),
            f"{a['activeUsers']:,}" if a else "—", f"{a['sessions']:,}" if a else "—", f"{a['screenPageViews']:,}" if a else "—",
            f"{b['clicks']:,.0f}" if b else "未確定", f"{b['impressions']:,.0f}" if b else "未確定", f"{b['position']:.1f}" if b else "未確定",
        ]) + " |")
    L += ["", "「未確定」は Search Console の数字がまだ確定していない日、「—」は GA4 に数字が無い日です。"]
    return "\n".join(L) + "\n"


def upsert_issue(body: str) -> str:
    import requests
    repo, token = os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"]
    api = f"https://api.github.com/repos/{repo}"
    h = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    requests.post(f"{api}/labels", headers=h, json={"name": LABEL, "color": "1f4d3a", "description": "毎日の数字（自動更新）"}, timeout=30)
    r = requests.get(f"{api}/issues", headers=h, params={"state": "open", "labels": LABEL, "per_page": 20}, timeout=30)
    r.raise_for_status()
    hit = next((i for i in r.json() if i.get("title") == TITLE and "pull_request" not in i), None)
    if hit:
        r = requests.patch(f"{api}/issues/{hit['number']}", headers=h, json={"body": body}, timeout=30)
    else:
        r = requests.post(f"{api}/issues", headers=h, json={"title": TITLE, "body": body, "labels": [LABEL]}, timeout=30)
    r.raise_for_status()
    return r.json()["html_url"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    prop = os.environ.get("GA4_PROPERTY_ID", "").strip()
    if not prop:
        sys.exit("ERROR: Secrets に GA4_PROPERTY_ID がありません")
    try:
        s, _ = g.google_session()
        site = g.gsc_site(s)
    except g.SetupError as e:
        sys.exit(f"ERROR: {e}")
    today = dt.datetime.now(g.JST).date()
    body = build(*fetch(s, prop, site, today), today)
    print(body)
    if not a.dry:
        print("Issue:", upsert_issue(body))
    return 0


if __name__ == "__main__":
    sys.exit(main())
