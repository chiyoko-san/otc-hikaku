#!/usr/bin/env python3
"""probe: 厚労省ページの添付ファイルと Excel の形を調べる（作りかけ）"""
import io, re, sys
import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin
import openpyxl

PAGE = "https://www.mhlw.go.jp/stf/seisakunitsuite/bunya/kenkou_iryou/iryouhoken/juuyou/otc.html"
UA = "Mozilla/5.0 (compatible; kusuri-compass-bot/1.0; +https://www.kusuri-compass.com/about/)"

def main():
    r = requests.get(PAGE, headers={"User-Agent": UA, "Accept-Language": "ja"}, timeout=60)
    print("page", r.status_code, len(r.content))
    r.encoding = r.apparent_encoding
    soup = BeautifulSoup(r.text, "lxml")
    links = []
    for a in soup.find_all("a", href=True):
        h = urljoin(PAGE, a["href"])
        if re.search(r"\.(xlsx?|pdf|csv)(\?|$)", h, re.I):
            t = " ".join(a.get_text(" ", strip=True).split())
            links.append((t, h)); print("LINK", t[:80], "|", h)
    for t, h in links:
        if not re.search(r"\.xlsx?(\?|$)", h, re.I):
            continue
        x = requests.get(h, headers={"User-Agent": UA}, timeout=120)
        print("\n=== XLSX", t[:60], h, x.status_code, len(x.content))
        try:
            wb = openpyxl.load_workbook(io.BytesIO(x.content), read_only=True, data_only=True)
        except Exception as e:
            print("  open failed:", e); continue
        for ws in wb.worksheets:
            rows = list(ws.iter_rows(values_only=True))
            print(f"  sheet {ws.title!r} rows={len(rows)} cols={max((len(r) for r in rows), default=0)}")
            for i, row in enumerate(rows[:9]):
                print("   ", i, [str(c)[:22] if c is not None else "" for c in row[:14]])
            for row in rows[-2:]:
                print("    ..", [str(c)[:22] if c is not None else "" for c in row[:14]])

if __name__ == "__main__":
    sys.exit(main())
