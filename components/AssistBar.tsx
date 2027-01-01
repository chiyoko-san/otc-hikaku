'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';

// 配置先: components/AssistBar.tsx
// app/template.tsx から全ページに差し込む。
//  - NoticeBar: 「上乗せ料金」への案内帯(/otc-similar/ 配下では出さない)。帯全体が1つのリンク
//  - FontSizeButton: 文字サイズ切替(標準→大→特大)。ヘッダー右側に置く(Header.tsx から使う)
//  - FloatingTools: 右下の「上へ」だけ。本文に重なる面積を小さくした
//  - BottomNav: 本文の最後の「ホームへ」「上乗せ料金を調べる」

const SIZES = [
  { key: 'std', label: '標準', px: '' },
  { key: 'lg', label: '大', px: '118%' },
  { key: 'xl', label: '特大', px: '136%' },
] as const;
type SizeKey = (typeof SIZES)[number]['key'];
const STORAGE_KEY = 'kc-font';

function applySize(key: SizeKey) {
  const s = SIZES.find((x) => x.key === key)!;
  document.documentElement.style.fontSize = s.px;
  try {
    if (s.px) localStorage.setItem(STORAGE_KEY, s.px);
    else localStorage.removeItem(STORAGE_KEY);
  } catch {
    /* ignore */
  }
}

/** 文字サイズ切替ボタン。tone="dark" は濃い背景のヘッダー用、"light" は白いヘッダー用の配色 */
export function FontSizeButton({ tone = 'dark' }: { tone?: 'dark' | 'light' }) {
  const [size, setSize] = useState<SizeKey>('std');

  useEffect(() => {
    try {
      const saved = localStorage.getItem(STORAGE_KEY);
      const hit = SIZES.find((x) => x.px === saved);
      if (hit) setSize(hit.key);
    } catch {
      /* ignore */
    }
  }, []);

  const next = () => {
    const i = SIZES.findIndex((x) => x.key === size);
    const n = SIZES[(i + 1) % SIZES.length].key;
    setSize(n);
    applySize(n);
  };

  const current = SIZES.find((x) => x.key === size)!;

  return (
    <button
      type="button"
      onClick={next}
      className={
        tone === 'light'
          ? 'inline-flex h-10 shrink-0 items-center gap-1 rounded-full border border-gray-400 px-3 text-sm font-bold text-brand-ink hover:bg-brand-light'
          : 'inline-flex h-10 shrink-0 items-center gap-1 rounded-full border border-white/50 px-3 text-sm font-bold text-white hover:bg-white/10'
      }
      aria-label={`文字の大きさを変える(今は${current.label})`}
    >
      <span aria-hidden="true">文字</span>
      <span>{current.label}</span>
    </button>
  );
}

export function NoticeBar() {
  const pathname = usePathname() || '';
  if (pathname.startsWith('/otc-similar')) return null;
  // トップページでは出さない（2026-12-30 試し版: 検索窓より目立つものを上に置かない。トップには特集の枠がある）
  if (pathname === '/') return null;
  return (
    <Link
      href="/otc-similar/"
      className="block border-b border-brand/15 bg-brand-light print:hidden"
      aria-label="2027年3月から始まる病院の薬の上乗せ料金について調べる"
    >
      {/* 2026-12-30 UI・UX改善④: 赤は注意にだけ使うので、お知らせの帯は薄い緑に。スマホでも1行に収める */}
      {/* 2026-12-31: スマホの文言に「一部」を戻した（対象は病院の薬の一部＝77成分。「すべての薬」と読まれないように）。
          かぎかっこを外して、幅 390px では1行のまま。375px 以下では2行になる */}
      <div className="mx-auto flex min-h-[44px] max-w-5xl items-center justify-between gap-3 px-5 py-1.5 md:px-6">
        <p className="min-w-0 text-sm leading-snug text-brand-deep md:text-base">
          <span className="sm:hidden">2027年3月〜 病院の薬の一部に上乗せ料金</span>
          <span className="hidden sm:inline">2027年3月から、病院の薬の一部に「上乗せ料金」が始まります</span>
        </p>
        <span className="shrink-0 text-sm font-bold text-brand-ink underline underline-offset-4 md:text-base">
          くわしく ›
        </span>
      </div>
    </Link>
  );
}

export function FloatingTools() {
  const [showTop, setShowTop] = useState(false);

  useEffect(() => {
    const onScroll = () => setShowTop(window.scrollY > 600);
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  }, []);

  if (!showTop) return null;

  return (
    <div className="fixed bottom-4 right-4 z-40 print:hidden">
      <button
        type="button"
        onClick={() => window.scrollTo({ top: 0, behavior: 'smooth' })}
        className="flex h-12 w-12 items-center justify-center rounded-full border border-gray-300 bg-white/95 text-lg font-bold text-brand-ink shadow-md"
        aria-label="ページの上へ"
      >
        ↑
      </button>
    </div>
  );
}

export function BottomNav() {
  const pathname = usePathname() || '';
  const inOtc = pathname.startsWith('/otc-similar');
  if (pathname === '/') return null;
  return (
    <nav
      className="mx-auto max-w-5xl px-5 pb-16 pt-10 print:hidden md:px-6"
      aria-label="ページ下のご案内"
    >
      <div className="flex flex-col gap-3 sm:flex-row sm:flex-wrap">
        <Link
          href="/"
          className="inline-flex min-h-[56px] items-center justify-center rounded-xl border-2 border-brand bg-white px-5 py-3 text-lg font-bold text-brand"
        >
          ホームへ戻る
        </Link>
        {inOtc ? (
          pathname !== '/otc-similar/' && (
            <Link
              href="/otc-similar/"
              className="inline-flex min-h-[56px] items-center justify-center rounded-xl bg-brand px-5 py-3 text-lg font-bold text-white"
            >
              上乗せ料金のトップへ
            </Link>
          )
        ) : (
          <Link
            href="/otc-similar/"
            className="inline-flex min-h-[56px] items-center justify-center rounded-xl bg-alert px-5 py-3 text-lg font-bold text-white"
          >
            上乗せ料金を調べる
          </Link>
        )}
      </div>
    </nav>
  );
}
