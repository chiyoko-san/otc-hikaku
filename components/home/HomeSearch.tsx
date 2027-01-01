'use client';

// 配置先: components/home/HomeSearch.tsx
//
// トップページのいちばん上に置く検索窓（2026-12-30 UI・UX改善の試し版）。
// - そのまま「検索」を押すと /search/?q= に送る（JavaScript が動かなくても使える普通のフォーム）。
// - 2文字以上入れると、薬の名前の候補を6件まで出す。候補は /api/medicine-index（ビルド時に作る
//   静的な一覧。CDN から配る）を、最初に文字を入れたときに1回だけ読み込んで、端末の中で探す。
//   Supabase には問い合わせない。
// - 候補を押すとその薬のページへ、いちばん下の行は入れた言葉での検索結果へ。

import Link from 'next/link';
import { useEffect, useMemo, useRef, useState } from 'react';

type IndexItem = { n: string; s: string; m: string; i?: string[] };

const MAX_SUGGEST = 6;

function norm(s: string) {
  // ひらがな→カタカナ、全角英数→半角、小文字化（「ばふぁりん」でも「バファリン」に当たるように）
  return s
    .normalize('NFKC')
    .toLowerCase()
    .replace(/[\u3041-\u3096]/g, (c) => String.fromCharCode(c.charCodeAt(0) + 0x60))
    .trim();
}

/** メーカー名の前後に付いた取り込み時のごみ（先頭の「／」、末尾の「HTML」）を表示のときだけ落とす */
function cleanMaker(m: string) {
  return (m || '').replace(/^[／/]\s*/, '').replace(/\s*HTML$/, '').trim();
}

export function HomeSearch() {
  const [q, setQ] = useState('');
  const [items, setItems] = useState<IndexItem[] | null>(null);
  const [open, setOpen] = useState(false);
  const loading = useRef(false);
  const box = useRef<HTMLDivElement>(null);

  // 最初に文字が入ったら、一覧を1回だけ読み込む
  useEffect(() => {
    if (q.trim().length < 1 || items || loading.current) return;
    loading.current = true;
    fetch('/api/medicine-index/')
      .then((r) => (r.ok ? r.json() : { items: [] }))
      .then((j) => setItems(Array.isArray(j.items) ? j.items : []))
      .catch(() => setItems([]));
  }, [q, items]);

  // 枠の外を押したら候補を閉じる
  useEffect(() => {
    const onDown = (e: MouseEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener('mousedown', onDown);
    return () => document.removeEventListener('mousedown', onDown);
  }, []);

  const suggest = useMemo(() => {
    const key = norm(q);
    if (!items || key.length < 2) return [];
    const head: IndexItem[] = [];
    const mid: IndexItem[] = [];
    const ing: IndexItem[] = [];
    for (const it of items) {
      const name = norm(it.n);
      if (name.startsWith(key)) head.push(it);
      else if (name.includes(key)) mid.push(it);
      else if ((it.i || []).some((x) => norm(x).includes(key))) ing.push(it);
      if (head.length >= MAX_SUGGEST) break;
    }
    return [...head, ...mid, ...ing].slice(0, MAX_SUGGEST);
  }, [q, items]);

  const show = open && q.trim().length >= 2;

  return (
    <div ref={box} className="relative">
      <form action="/search/" method="get" role="search" className="flex gap-2">
        <label className="relative block min-w-0 flex-1">
          <span className="sr-only">薬の名前・成分名で検索</span>
          <svg
            viewBox="0 0 24 24"
            width="24"
            height="24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2.2"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
            className="pointer-events-none absolute left-4 top-1/2 -translate-y-1/2 text-brand"
          >
            <circle cx="11" cy="11" r="7" />
            <path d="m20 20-3.5-3.5" />
          </svg>
          <input
            type="search"
            name="q"
            value={q}
            onChange={(e) => {
              setQ(e.target.value);
              setOpen(true);
            }}
            onFocus={() => setOpen(true)}
            onKeyDown={(e) => {
              if (e.key === 'Escape') setOpen(false);
            }}
            inputMode="search"
            autoComplete="off"
            enterKeyHint="search"
            placeholder="薬の名前・成分名"
            aria-describedby="home-search-hint"
            className="h-14 w-full rounded-xl border-2 border-brand bg-white shadow-sm pl-12 pr-3 text-lg text-brand-ink placeholder:text-gray-500 focus:outline-none focus:ring-4 focus:ring-brand/20 md:h-16 md:text-xl"
          />
        </label>
        <button
          type="submit"
          className="h-14 flex-none rounded-xl bg-brand shadow-sm px-5 text-lg font-bold text-white hover:bg-brand-dark md:h-16 md:px-8 md:text-xl"
        >
          検索
        </button>
      </form>
      <p id="home-search-hint" className="mt-2 text-sm text-gray-600 md:text-base">
        箱に書いてある商品名でも、成分名でも探せます。例：バファリン、ロキソプロフェン
      </p>

      {show ? (
        <div className="absolute left-0 right-0 top-[60px] z-30 overflow-hidden rounded-xl border border-gray-300 bg-white md:top-[68px]">
          {items === null ? (
            <p className="px-4 py-3 text-base text-gray-600">候補を読み込んでいます…</p>
          ) : (
            <ul>
              {suggest.map((it) => (
                <li key={it.s} className="border-b border-gray-100">
                  <Link
                    href={`/medicines/${it.s}/`}
                    className="flex min-h-[52px] items-center justify-between gap-3 px-4 py-2 hover:bg-brand-light"
                  >
                    <span className="min-w-0">
                      <span className="block text-base font-bold text-brand-ink md:text-lg">{it.n}</span>
                      {cleanMaker(it.m) ? <span className="block text-sm text-gray-600">{cleanMaker(it.m)}</span> : null}
                    </span>
                    <span className="shrink-0 text-gray-400" aria-hidden="true">
                      ›
                    </span>
                  </Link>
                </li>
              ))}
              <li>
                <Link
                  href={`/search/?q=${encodeURIComponent(q.trim())}`}
                  className="flex min-h-[52px] items-center px-4 py-2 text-base font-bold text-brand-ink underline underline-offset-4 hover:bg-brand-light md:text-lg"
                >
                  「{q.trim()}」の検索結果をすべて見る
                </Link>
              </li>
            </ul>
          )}
        </div>
      ) : null}
    </div>
  );
}
