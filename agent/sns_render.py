#!/usr/bin/env python3
"""
sns_render.py — SNS に載せる画像（図解カード・4コマ漫画）をコードで組み立てる

画像生成AIは使わない。Claude が書いた台本（文字）を、決まった型の HTML に流し込み、ブラウザで撮って PNG にする。
  - 薬の名前や金額の文字が崩れない（文字はそのまま文字として描く）
  - サイトと同じ見た目: 深緑 1色の線画、赤は「増える額」だけ、白地に薄い線
  - 登場人物は2人だけ: 「わたし」（薬をもらう人）と「コンパスくん」（サイトの案内役）
  - 小道具はサイトのアイコン（lib/icon-paths.ts）をそのまま使う

単体で試す:
  python agent/sns_render.py            # agent/out/sns/sample-card.png と sample-manga.png を作る
必要: pip install playwright && python -m playwright install --with-deps chromium、日本語フォント（fonts-noto-cjk）
"""
from __future__ import annotations

import html
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GREEN = "#1f4d3a"
RED = "#b42318"
TEAL = "#5CE0C9"
INK = "#1c1917"
GRAY = "#6b7280"
LINE = "#d6d3d1"
FONT = "'Noto Sans CJK JP','Noto Sans JP','Hiragino Sans','Yu Gothic',sans-serif"

FACES = ("futsu", "egao", "odoroki", "komari")


def esc(s) -> str:
    """HTML に入れる文字。「第2類」「57円」「3月1日」が行の途中で割れないよう、数字の前後に改行禁止の印を入れる"""
    t = html.escape(str(s or ""), quote=True)
    t = re.sub(r"(第|約|あと)(?=[0-9０-９])", "\\1\u2060", t)
    return re.sub(r"([0-9０-９])(?=[類円日割錠月年分個枚本包回倍歳%％])", "\\1\u2060", t)


def load_icons() -> dict[str, str]:
    """サイトのアイコン（48x48 の線画）を読む"""
    try:
        ts = (ROOT / "lib" / "icon-paths.ts").read_text(encoding="utf-8")
    except OSError:
        return {}
    out = {}
    for key, body in re.findall(r"\n  '([a-z0-9-]+)':\s*\n\s*\"((?:[^\"\\]|\\.)*)\"", ts):
        out[key] = body.replace('\\"', '"')
    return out


ICONS = load_icons()


def icon_svg(key: str, size: int, color: str = GREEN, width: float = 2.2) -> str:
    body = ICONS.get(key or "")
    if not body:
        return ""
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 48 48" fill="none" stroke="{color}" '
            f'stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round" style="color:{color}">{body}</svg>')


# ───────────────────────── 登場人物 ─────────────────────────

def _face(cx: float, ey: float, kind: str) -> str:
    """顔の部品。cx=顔の中心x、ey=目の高さ"""
    l, r = cx - 21, cx + 21
    if kind == "egao":
        eyes = (f'<path d="M{l - 9} {ey + 3} Q{l} {ey - 9} {l + 9} {ey + 3}"/>'
                f'<path d="M{r - 9} {ey + 3} Q{r} {ey - 9} {r + 9} {ey + 3}"/>')
        mouth = f'<path d="M{cx - 17} {ey + 19} Q{cx} {ey + 41} {cx + 17} {ey + 19} Z" fill="#fff"/>'
        extra = ""
    elif kind == "odoroki":
        eyes = (f'<circle cx="{l}" cy="{ey}" r="8" fill="#fff"/><circle cx="{l}" cy="{ey}" r="2.6" fill="{GREEN}" stroke="none"/>'
                f'<circle cx="{r}" cy="{ey}" r="8" fill="#fff"/><circle cx="{r}" cy="{ey}" r="2.6" fill="{GREEN}" stroke="none"/>')
        mouth = f'<ellipse cx="{cx}" cy="{ey + 29}" rx="7" ry="9.5" fill="#fff"/>'
        extra = f'<path d="M{cx + 62} {ey - 52} l11 -15 M{cx + 74} {ey - 36} l17 -7 M{cx + 54} {ey - 62} l2 -17"/>'
    elif kind == "komari":
        eyes = (f'<circle cx="{l}" cy="{ey + 2}" r="5" fill="{GREEN}" stroke="none"/><circle cx="{r}" cy="{ey + 2}" r="5" fill="{GREEN}" stroke="none"/>'
                f'<path d="M{l - 12} {ey - 10} L{l + 9} {ey - 17} M{r + 12} {ey - 10} L{r - 9} {ey - 17}"/>')
        mouth = f'<path d="M{cx - 14} {ey + 28} q7 -9 14 0 t14 0"/>'
        extra = f'<path d="M{cx + 60} {ey - 34} c-9 12 -9 20 0 20 s9 -8 0 -20z" fill="#fff"/>'
    else:  # futsu
        eyes = (f'<circle cx="{l}" cy="{ey}" r="5" fill="{GREEN}" stroke="none"/>'
                f'<circle cx="{r}" cy="{ey}" r="5" fill="{GREEN}" stroke="none"/>')
        mouth = f'<path d="M{cx - 12} {ey + 23} Q{cx} {ey + 32} {cx + 12} {ey + 23}"/>'
        extra = ""
    return eyes + mouth + extra


def chara_svg(who: str, face: str, size: int = 210) -> str:
    """who: 'A'=わたし（人） / 'B'=コンパスくん"""
    face = face if face in FACES else "futsu"
    head = (f'<svg width="{size}" height="{int(size * 1.1)}" viewBox="0 0 200 220" fill="none" stroke="{GREEN}" '
            f'stroke-width="5" stroke-linecap="round" stroke-linejoin="round">')
    if who == "B":
        body = (
            f'<circle cx="100" cy="20" r="11" fill="#fff"/>'
            f'<circle cx="100" cy="122" r="86" fill="#fff" stroke-width="6"/>'
            f'<circle cx="100" cy="122" r="72" stroke-width="1.6" opacity=".45"/>'
            f'<path d="M100 44v9M100 191v9M22 122h9M169 122h9" stroke-width="3.2"/>'
            f'<g transform="rotate(24 100 76)"><path d="M100 54 L108 76 L92 76 Z" fill="{TEAL}" stroke-width="3"/>'
            f'<path d="M92 76 L108 76 L100 98 Z" fill="{GREEN}" stroke-width="3"/></g>'
            + _face(100, 122, face)
        )
    else:
        body = (
            f'<path d="M36 220 C36 176 62 158 100 158 C138 158 164 176 164 220" fill="#fff"/>'
            f'<path d="M84 160 L100 178 L116 160"/>'
            f'<circle cx="100" cy="94" r="58" fill="#fff"/>'
            f'<path d="M41 96 C30 36 80 12 106 20 C148 14 174 56 159 98 C152 78 134 64 113 62 C88 59 62 68 49 90 Z" fill="{GREEN}"/>'
            + _face(100, 104, face)
        )
    return head + body + "</svg>"


# ───────────────────────── 図解カード（1080×1080） ─────────────────────────

BASE_CSS = f"""
*{{box-sizing:border-box;margin:0;padding:0}}
html,body{{background:#fff}}
body{{font-family:{FONT};color:{INK};-webkit-font-smoothing:antialiased;font-feature-settings:"palt"}}
.brand{{flex:none;white-space:nowrap;font-weight:900;font-size:30px;color:{GREEN};letter-spacing:.02em}}
.brand b{{color:{GREEN}}}
.foot{{font-size:24px;color:{GRAY};line-height:1.5}}
"""


def card_html(card: dict, source_note: str) -> str:
    big_color = RED if card.get("big_is_increase") else GREEN
    points = "".join(f'<li><span class="dot"></span><span>{esc(p)}</span></li>' for p in (card.get("points") or [])[:3])
    big = esc(card.get("big", ""))
    big_size = 230 if len(str(card.get("big", ""))) <= 4 else 180 if len(str(card.get("big", ""))) <= 6 else 130
    head_size = 62 if len(str(card.get("headline", ""))) <= 16 else 52
    return f"""<!doctype html><html lang="ja"><head><meta charset="utf-8"><style>{BASE_CSS}
.page{{width:1080px;height:1080px;padding:72px 80px 56px;display:flex;flex-direction:column;border:14px solid {GREEN}}}
.top{{display:flex;justify-content:space-between;align-items:flex-start}}
.kicker{{display:inline-block;font-size:30px;font-weight:700;color:{GREEN};border:3px solid {GREEN};border-radius:999px;padding:8px 28px}}
h1{{font-size:{head_size}px;line-height:1.35;font-weight:900;margin-top:36px;letter-spacing:.01em;word-break:auto-phrase;text-wrap:balance}}
.bigrow{{display:flex;align-items:baseline;gap:14px;margin-top:38px;color:{big_color}}}
.big{{font-size:{big_size}px;font-weight:900;line-height:1;letter-spacing:-.02em;font-feature-settings:"tnum"}}
.unit{{font-size:76px;font-weight:900}}
.bignote{{font-size:34px;font-weight:700;color:{INK};margin-top:14px}}
ul{{list-style:none;margin-top:auto;padding-top:30px;border-top:2px solid {LINE}}}
li{{display:flex;gap:18px;font-size:36px;line-height:1.5;font-weight:500;margin-top:12px;word-break:auto-phrase}}
.dot{{flex:none;width:14px;height:14px;border-radius:50%;background:{GREEN};margin-top:22px}}
.bottom{{display:flex;justify-content:space-between;align-items:flex-end;margin-top:34px;gap:30px}}
</style></head><body><div class="page">
<div class="top"><span class="kicker">{esc(card.get("kicker", ""))}</span>{icon_svg(card.get("icon", ""), 150, GREEN, 1.8)}</div>
<h1>{esc(card.get("headline", ""))}</h1>
<div class="bigrow"><span class="big">{big}</span><span class="unit">{esc(card.get("big_unit", ""))}</span></div>
<div class="bignote">{esc(card.get("big_note", ""))}</div>
<ul>{points}</ul>
<div class="bottom"><div class="foot">{esc(source_note)}</div><div class="brand">クスリノコンパス</div></div>
</div></body></html>"""


# ───────────────────────── 4コマ漫画（1080×1350） ─────────────────────────

def manga_html(manga: dict, source_note: str) -> str:
    panels = []
    for n, p in enumerate((manga.get("panels") or [])[:4], 1):
        who = "B" if p.get("who") == "B" else "A"
        say = str(p.get("say", ""))
        size = 44 if len(say) <= 20 else 38 if len(say) <= 30 else 34
        note = f'<div class="note">{esc(p.get("note"))}</div>' if p.get("note") else ""
        prop = f'<div class="prop">{icon_svg(p.get("icon", ""), 92, GREEN, 2)}</div>' if p.get("icon") in ICONS else ""
        name = "コンパスくん" if who == "B" else "わたし"
        panels.append(f"""<section class="panel {'right' if who == 'B' else 'left'}">
<div class="num">{n}</div>{note}
<div class="chara">{chara_svg(who, p.get("face", "futsu"), 168)}<div class="name">{name}</div></div>
<div class="bubble"><p style="font-size:{size}px">{esc(say)}</p>{prop}</div>
</section>""")
    return f"""<!doctype html><html lang="ja"><head><meta charset="utf-8"><style>{BASE_CSS}
.page{{width:1080px;height:1350px;padding:36px 44px 26px;display:flex;flex-direction:column;overflow:hidden}}
header{{flex:none;display:flex;align-items:center;gap:22px;height:84px}}
.tag{{flex:none;font-size:28px;font-weight:900;color:#fff;background:{GREEN};border-radius:10px;padding:8px 18px}}
h1{{font-size:46px;font-weight:900;line-height:1.2;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.panels{{flex:1;min-height:0;display:grid;grid-template-rows:repeat(4,minmax(0,1fr));gap:14px;margin-top:8px}}
.panel{{position:relative;border:5px solid {GREEN};border-radius:18px;display:flex;align-items:center;gap:34px;padding:10px 30px 10px 34px;overflow:hidden}}
.panel.right{{flex-direction:row-reverse;padding:10px 34px 10px 30px}}
.num{{position:absolute;top:0;left:0;width:50px;height:50px;background:{GREEN};color:#fff;font-size:30px;font-weight:900;display:flex;align-items:center;justify-content:center;border-bottom-right-radius:16px}}
.note{{position:absolute;top:0;left:50px;height:46px;display:flex;align-items:center;padding:0 22px;font-size:26px;font-weight:700;color:{GREEN};background:#eef3f0;border-bottom-right-radius:14px}}
.chara{{flex:none;width:190px;text-align:center;margin-top:26px;line-height:1}}
.name{{font-size:21px;font-weight:700;color:{GRAY};margin-top:4px}}
.bubble{{position:relative;flex:1;min-height:130px;border:4px solid {INK};border-radius:30px;padding:18px 32px;display:flex;align-items:center;gap:18px;background:#fff;margin-top:26px}}
.bubble p{{flex:1;font-weight:700;line-height:1.42;word-break:auto-phrase;overflow-wrap:anywhere;line-break:strict;text-wrap:balance}}
.bubble:before{{content:"";position:absolute;top:50%;width:30px;height:30px;background:#fff;border-left:4px solid {INK};border-bottom:4px solid {INK};}}
.left .bubble:before{{left:-19px;transform:translateY(-50%) rotate(45deg)}}
.right .bubble:before{{right:-19px;transform:translateY(-50%) rotate(225deg)}}
.prop{{flex:none}}
.bottom{{flex:none;display:flex;justify-content:space-between;align-items:center;margin-top:14px;gap:30px}}
.foot{{font-size:21px}}
</style></head><body><div class="page">
<header><span class="tag">4コマ</span><h1>{esc(manga.get("title", ""))}</h1></header>
<div class="panels">{''.join(panels)}</div>
<div class="bottom"><div class="foot">{esc(source_note)}</div><div class="brand">クスリノコンパス</div></div>
</div></body></html>"""


def render_png(html_text: str, out: Path, width: int, height: int) -> Path:
    """HTML をブラウザで開いて PNG にする"""
    from playwright.sync_api import sync_playwright
    out.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("CHROME_PATH") or None, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
        page.set_content(html_text, wait_until="load")
        page.evaluate("document.fonts.ready")
        page.wait_for_timeout(200)
        page.screenshot(path=str(out), type="png")
        browser.close()
    return out


def render(kind: str, data: dict, out: Path, source_note: str) -> Path:
    if kind == "manga":
        return render_png(manga_html(data, source_note), out, 1080, 1350)
    return render_png(card_html(data, source_note), out, 1080, 1080)


if __name__ == "__main__":
    out = ROOT / "agent" / "out" / "sns"
    note = "金額は薬価から計算した目安です。出典: 厚生労働省の公表資料・薬価基準"
    render("card", {"kicker": "上乗せ料金 2027年3月1日から", "headline": "ロキソニン錠60mgを1か月分もらうと", "big": "約57", "big_unit": "円",
                    "big_note": "3割負担の人で増える額（30日分・90錠）", "big_is_increase": True, "icon": "jozai",
                    "points": ["薬代の4分の1が上乗せ料金になります", "ジェネリックは薬価が安いぶん少なくなります", "子ども・入院中などは対象外です"]},
           out / "sample-card.png", note)
    render("manga", {"title": "同じ成分の市販薬、あるの？", "panels": [
        {"who": "A", "face": "komari", "say": "花粉症の薬、来年3月から少し高くなるって聞いたけど…", "note": "ある日の薬局で", "icon": "hanamizu"},
        {"who": "B", "face": "futsu", "say": "アレグラは対象です。薬代の4分の1が上乗せされます", "icon": "en"},
        {"who": "A", "face": "odoroki", "say": "えっ、同じ成分の市販薬もあるの？"},
        {"who": "B", "face": "egao", "say": "あります。違いは対象年齢と使える症状。名前で調べられますよ", "icon": "cart"}]},
           out / "sample-manga.png", note)
    print("作成:", out)
