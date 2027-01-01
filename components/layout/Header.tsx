'use client';

import Link from 'next/link';
import { useState, useEffect } from 'react';
import { usePathname } from 'next/navigation';
import { FontSizeButton } from '@/components/AssistBar';
import { TRIAL } from '@/lib/design-trial';

// 2027-01-01 試し版: 白いヘッダー（lib/design-trial.ts の whiteHeader で切り替え）
const W = TRIAL.whiteHeader;

// 2026-12-30 UI・UX改善の試し版: 主なメニューを「探し方」の5つに整理。
// 被害報告は主なメニューと分けて置く（PC は右端の小さめのリンク、スマホはメニューの下の段）。
const NAV_ITEMS = [
  { href: '/medicines/', label: '薬を探す' },
  { href: '/symptoms/', label: '症状から探す' },
  { href: '/switch/', label: '処方薬から探す' },
  { href: '/ingredients/', label: '成分を調べる' },
  { href: '/columns/', label: 'お役立ち情報' },
];

const REPORT_ITEMS = [
  { href: '/damage-reports/', label: '被害報告を見る' },
  { href: '/damage-reports/submit/', label: '被害を報告する' },
];

export function Header() {
  const [open, setOpen] = useState(false);
  const pathname = usePathname();

  // ページ遷移時にメニューを自動で閉じる
  useEffect(() => {
    setOpen(false);
  }, [pathname]);

  // メニュー開いている間は body のスクロールを止める
  useEffect(() => {
    if (open) {
      document.body.style.overflow = 'hidden';
    } else {
      document.body.style.overflow = '';
    }
    return () => {
      document.body.style.overflow = '';
    };
  }, [open]);

  return (
    <>
      <header className={W ? 'sticky top-0 z-40 border-b border-gray-200 bg-white shadow-sm' : 'sticky top-0 z-40 bg-brand-deep shadow-md'}>
        <div className="container-wide flex items-center justify-between gap-3 py-3">
          <Link
            href="/"
            className={W ? 'flex-shrink-0 text-xl font-bold tracking-tight text-brand-ink' : 'flex-shrink-0 text-xl font-bold tracking-tight text-white'}
          >
            クスリノ<em className={W ? 'not-italic text-[#0a78c8]' : 'not-italic text-brand-bright'}>コンパス</em>
          </Link>

          {/* PC: 横並びナビ */}
          <nav className="hidden md:flex items-center gap-1">
            {NAV_ITEMS.map((n) => (
              <Link
                key={n.href}
                href={n.href}
                className={
                  W
                    ? 'whitespace-nowrap rounded px-3 py-2 text-base font-bold text-brand-ink transition hover:bg-brand-light'
                    : 'whitespace-nowrap rounded px-3 py-2 text-base font-bold text-white transition hover:bg-white/10'
                }
              >
                {n.label}
              </Link>
            ))}
            <Link
              href="/damage-reports/"
              className={
                W
                  ? 'ml-3 whitespace-nowrap border-l border-gray-300 pl-4 text-sm text-gray-600 underline underline-offset-4 hover:text-brand'
                  : 'ml-3 whitespace-nowrap border-l border-white/30 pl-4 text-sm text-white/80 underline underline-offset-4 hover:text-white'
              }
            >
              被害報告
            </Link>
          </nav>

          {/* 右側: 文字サイズ + (スマホ)メニュー */}
          <div className="flex items-center gap-2">
            <FontSizeButton tone={W ? 'light' : 'dark'} />
            <button
              type="button"
              className={
                W
                  ? 'md:hidden -mr-2 inline-flex h-10 w-10 items-center justify-center rounded text-brand-ink hover:bg-brand-light'
                  : 'md:hidden -mr-2 inline-flex h-10 w-10 items-center justify-center rounded text-white hover:bg-white/10'
              }
              aria-label={open ? 'メニューを閉じる' : 'メニューを開く'}
              aria-expanded={open}
              aria-controls="mobile-nav"
              onClick={() => setOpen((v) => !v)}
            >
              {open ? (
                // ✕ アイコン
                <svg
                  xmlns="http://www.w3.org/2000/svg"
                  width="24"
                  height="24"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                >
                  <path d="M18 6 6 18" />
                  <path d="m6 6 12 12" />
                </svg>
              ) : (
                // ハンバーガーアイコン
                <svg
                  xmlns="http://www.w3.org/2000/svg"
                  width="24"
                  height="24"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                >
                  <path d="M4 6h16" />
                  <path d="M4 12h16" />
                  <path d="M4 18h16" />
                </svg>
              )}
            </button>
          </div>
        </div>
      </header>

      {/* スマホ: ドロワー */}
      {open && (
        <div
          className="fixed inset-0 z-50 md:hidden"
          role="dialog"
          aria-modal="true"
        >
          {/* 背景オーバーレイ */}
          <div
            className="absolute inset-0 bg-black/40"
            onClick={() => setOpen(false)}
          />

          {/* メニュー本体(右からスライドイン風) */}
          <nav
            id="mobile-nav"
            className="absolute right-0 top-0 h-full w-80 max-w-[88%] overflow-y-auto bg-white shadow-xl"
          >
            <div className="flex items-center justify-between border-b border-gray-200 px-5 py-4">
              <span className="text-base font-bold text-brand-ink">
                メニュー
              </span>
              <button
                type="button"
                onClick={() => setOpen(false)}
                aria-label="メニューを閉じる"
                className="-mr-2 inline-flex h-10 w-10 items-center justify-center rounded text-gray-700 hover:bg-gray-100"
              >
                <svg
                  xmlns="http://www.w3.org/2000/svg"
                  width="22"
                  height="22"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                >
                  <path d="M18 6 6 18" />
                  <path d="m6 6 12 12" />
                </svg>
              </button>
            </div>

            <ul className="p-3">
              {NAV_ITEMS.map((n) => (
                <li key={n.href}>
                  <Link
                    href={n.href}
                    className="flex min-h-[52px] items-center justify-between rounded-lg px-4 py-3 text-lg font-bold text-brand-ink hover:bg-brand-light"
                    onClick={() => setOpen(false)}
                  >
                    <span>{n.label}</span>
                    <span className="text-gray-400">›</span>
                  </Link>
                </li>
              ))}
            </ul>

            <div className="border-t border-gray-200 px-3 py-2">
              <p className="px-4 pt-2 text-sm font-bold text-gray-600">被害報告</p>
              <ul>
                {REPORT_ITEMS.map((n) => (
                  <li key={n.href}>
                    <Link
                      href={n.href}
                      className="flex min-h-[48px] items-center justify-between rounded-lg px-4 py-2 text-base text-brand-ink hover:bg-brand-light"
                      onClick={() => setOpen(false)}
                    >
                      <span>{n.label}</span>
                      <span className="text-gray-400">›</span>
                    </Link>
                  </li>
                ))}
              </ul>
            </div>

            <div className="border-t border-gray-200 p-5">
              <Link
                href="/akinator/"
                className="btn-primary min-h-[52px] w-full justify-center text-base"
                onClick={() => setOpen(false)}
              >
                質問に答えて薬を探す
              </Link>
            </div>

            <div className="border-t border-gray-200 px-5 py-4 text-sm text-gray-600">
              <Link
                href="/about/"
                className="block py-2 hover:text-brand"
                onClick={() => setOpen(false)}
              >
                サイトについて
              </Link>
              <Link
                href="/privacy/"
                className="block py-2 hover:text-brand"
                onClick={() => setOpen(false)}
              >
                プライバシーポリシー
              </Link>
              <Link
                href="/contact/"
                className="block py-2 hover:text-brand"
                onClick={() => setOpen(false)}
              >
                お問い合わせ
              </Link>
            </div>
          </nav>
        </div>
      )}
    </>
  );
}
