#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
layout_patrol.py — 本番サイトをスマホ幅で開いて、横にはみ出しているページを見つける

2026-12-04 追加:
  検索結果のカードが画面からはみ出し、ページ全体が横に広がる崩れが見つかった（列幅を指定していないグリッドが原因）。
  同じ種類の崩れを人が気づく前に見つけるため、代表ページを毎週スマホ幅（390px）で開いて確認する。

確認すること（ページごと）:
  - ページの横幅が画面幅より広くないか（document.scrollWidth > 画面幅）
  - はみ出している要素（右端が画面の外に出ている要素）のうち、横スクロールの箱（表など）の中にあるものは除き、
    原因になっている要素を最大5つ、タグ名・class・文字の先頭で報告する
  - はみ出していたページはスクリーンショットを保存（layout_patrol/ フォルダ）

対象ページ:
  - 固定のページ（トップ、検索、一覧、上乗せ料金、切替、コラム一覧など）
  - サイトマップから毎回ランダムに選ぶ薬ページ・切替ページ・成分ページ・コラム

使い方:
  python scripts/layout_patrol.py                 # 結果を表示し、layout_patrol.md に書く。崩れがあれば終了コード1
  python scripts/layout_patrol.py --sample 30     # サイトマップから選ぶ数（既定 20）
  python scripts/layout_patrol.py --base http://localhost:3000   # 手元やPreviewで試す

必要: pip install playwright && python -m playwright install --with-deps chromium
"""
from __future__ import annotations

import argparse
import os
import random
import re
import sys
import urllib.request
from pathlib import Path

WIDTH = 390   # iPhone 14 などの幅
HEIGHT = 844

FIXED_PATHS = [
    "/",
    "/search/?q=%E4%B8%8D%E7%9C%A0",        # 不眠（今回崩れが見つかったページ）
    "/search/?q=%E9%A0%AD%E7%97%9B",        # 頭痛
    "/search/?q=%E3%83%AD%E3%82%AD%E3%82%BD%E3%83%8B%E3%83%B3",  # ロキソニン
    "/medicines/", "/medicines/index/",
    "/ingredients/", "/symptoms/", "/categories/cold/", "/categories/kampo/",
    "/switch/", "/switch/allegra/", "/switch/loxonin/", "/switch/mukosuta/",
    "/otc-similar/", "/otc-similar/all/", "/otc-similar/name/", "/otc-similar/use/",
    "/otc-similar/quick/", "/otc-similar/ranking/", "/otc-similar/simulator/",
    "/otc-similar/photo/", "/otc-similar/pharmacy/",
    "/columns/", "/akinator/", "/damage-reports/", "/contact/", "/about/",
]

# はみ出している要素を探す（横スクロールの箱の中は除く）
FIND_OVERFLOW_JS = r"""
() => {
  const W = document.documentElement.clientWidth;
  const sw = Math.max(document.documentElement.scrollWidth, document.body ? document.body.scrollWidth : 0);
  const inScroller = (el) => {
    for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
      const ox = getComputedStyle(p).overflowX;
      if (ox === 'auto' || ox === 'scroll' || ox === 'hidden' || ox === 'clip') return true;
    }
    return false;
  };
  const bad = [];
  for (const el of document.querySelectorAll('body *')) {
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) continue;
    if (r.right <= W + 1) continue;
    if (inScroller(el)) continue;
    const st = getComputedStyle(el);
    if (st.position === 'fixed') continue;
    bad.push({ el, right: r.right });
  }
  // 一番外側の原因だけ残す（子が同じ理由ではみ出している分は省く）
  const roots = bad.filter((b) => !bad.some((o) => o !== b && o.el.contains(b.el) && o.right >= b.right - 1));
  const describe = (el) => {
    const cls = (el.getAttribute('class') || '').split(/\s+/).slice(0, 8).join(' ');
    const txt = (el.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 40);
    return `<${el.tagName.toLowerCase()} class="${cls}"> ${txt}`;
  };
  return { clientWidth: W, scrollWidth: sw, offenders: roots.slice(0, 5).map((b) => ({ right: Math.round(b.right), what: describe(b.el) })) };
}
"""


def sitemap_sample(base: str, n: int) -> list[str]:
    """サイトマップ（目次 → 4本）から、種類ごとに偏らないようにランダムに選ぶ"""
    def fetch(url):
        req = urllib.request.Request(url, headers={"User-Agent": "kusuri-compass-layout-patrol"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.read().decode("utf-8", "replace")
    try:
        index = fetch(f"{base}/sitemap.xml")
        maps = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", index)
        urls: list[str] = []
        for m in maps:
            if m.endswith(".xml"):
                urls += re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", fetch(m))
            else:
                urls.append(m)
    except Exception as e:  # サイトマップが取れなくても固定ページだけで続ける
        print(f"[patrol] サイトマップを読めなかった: {e}", file=sys.stderr)
        return []
    paths = [re.sub(r"^https?://[^/]+", "", u) for u in urls]
    groups: dict[str, list[str]] = {}
    for p in paths:
        key = p.split("/")[1] if p.count("/") > 1 else "top"
        groups.setdefault(key, []).append(p)
    rnd = random.Random()
    out: list[str] = []
    while len(out) < n and any(groups.values()):
        for key in list(groups):
            if groups[key] and len(out) < n:
                out.append(groups[key].pop(rnd.randrange(len(groups[key]))))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=os.environ.get("SITE_URL", "https://www.kusuri-compass.com"))
    ap.add_argument("--sample", type=int, default=20)
    a = ap.parse_args()
    base = a.base.rstrip("/")

    from playwright.sync_api import sync_playwright

    paths = list(dict.fromkeys(FIXED_PATHS + sitemap_sample(base, a.sample)))
    shots = Path("layout_patrol")
    shots.mkdir(exist_ok=True)
    problems, errors = [], []

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("CHROME_PATH") or None)
        ctx = browser.new_context(viewport={"width": WIDTH, "height": HEIGHT}, device_scale_factor=2,
                                  is_mobile=True, has_touch=True, locale="ja-JP",
                                  user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
                                             "(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1 kusuri-compass-layout-patrol")
        page = ctx.new_page()
        for i, path in enumerate(paths, 1):
            url = base + path
            try:
                resp = page.goto(url, wait_until="networkidle", timeout=60000)
                status = resp.status if resp else 0
                if status >= 400:
                    errors.append((path, f"HTTP {status}"))
                    print(f"[{i}/{len(paths)}] {path}  HTTP {status}")
                    continue
                page.wait_for_timeout(500)
                res = page.evaluate(FIND_OVERFLOW_JS)
                over = res["scrollWidth"] - res["clientWidth"]
                if over > 1:
                    name = re.sub(r"[^A-Za-z0-9_-]+", "_", path.strip("/")) or "top"
                    page.screenshot(path=str(shots / f"{name[:80]}.png"), full_page=False)
                    problems.append((path, over, res["offenders"]))
                    print(f"[{i}/{len(paths)}] {path}  ✗ 横に {over}px はみ出し")
                    for o in res["offenders"]:
                        print(f"      右端 {o['right']}px  {o['what']}")
                else:
                    print(f"[{i}/{len(paths)}] {path}  ✓")
            except Exception as e:
                errors.append((path, type(e).__name__))
                print(f"[{i}/{len(paths)}] {path}  開けなかった: {e}")
        browser.close()

    lines = [f"スマホ幅 {WIDTH}px で {len(paths)} ページを確認しました。", ""]
    if problems:
        lines += [f"## 横にはみ出しているページ {len(problems)}件", "", "| ページ | はみ出し | 原因の候補 |", "| --- | --- | --- |"]
        for path, over, offs in problems:
            cause = "<br>".join(f"`{o['what'][:90]}`" for o in offs[:3]) or "（特定できず）"
            lines.append(f"| {base}{path} | {over}px | {cause} |")
        lines.append("")
        lines.append("スクリーンショットはこの実行の Artifacts（layout-patrol）にあります。")
    else:
        lines.append("横にはみ出しているページはありませんでした。")
    if errors:
        lines += ["", f"## 開けなかったページ {len(errors)}件", ""] + [f"- {base}{p}（{why}）" for p, why in errors]
    lines += ["", "検査ロジック: `scripts/layout_patrol.py`"]
    text = "\n".join(lines) + "\n"
    Path("layout_patrol.md").write_text(text, encoding="utf-8")
    print("\n" + text)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
