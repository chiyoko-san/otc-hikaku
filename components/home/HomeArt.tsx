// 配置先: components/home/HomeArt.tsx
//
// 2027-01-01 試し版: トップページの絵。すべて自前で描いた SVG（他社の写真・パッケージ画像は使わない）。
// 飾りなので読み上げ対象から外す。十字のマークは使わない（サイトの決まり）。

import { Icon } from '@/components/icons/Icon';

/** 最初の画面の右に置くイラスト（薬の箱・びん・錠剤シート・虫めがね） */
export function HeroArt({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 360 260"
      className={className}
      role="img"
      aria-hidden="true"
      focusable="false"
      xmlns="http://www.w3.org/2000/svg"
    >
      {/* 背景のやわらかい形 */}
      <path d="M40 150c0-70 60-120 140-120s150 40 150 110-70 100-150 100S40 220 40 150z" fill="#d5e6f7" />
      <circle cx="312" cy="52" r="10" fill="#f3cf72" />
      <circle cx="58" cy="70" r="6" fill="#9cc3ea" />
      <circle cx="330" cy="200" r="5" fill="#9cc3ea" />
      {/* 床の影 */}
      <ellipse cx="185" cy="226" rx="128" ry="10" fill="#b9d4ee" />

      {/* 薬の箱 */}
      <g>
        <rect x="70" y="96" width="112" height="128" rx="8" fill="#ffffff" stroke="#0b5cab" strokeWidth="3" />
        <rect x="70" y="96" width="112" height="34" rx="8" fill="#0b5cab" />
        <rect x="70" y="118" width="112" height="12" fill="#0b5cab" />
        <rect x="84" y="106" width="52" height="8" rx="4" fill="#ffffff" opacity=".9" />
        <circle cx="126" cy="164" r="20" fill="#e8f1fb" stroke="#0b5cab" strokeWidth="3" />
        <path d="M117 164l6 6 12-13" fill="none" stroke="#0b5cab" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" />
        <rect x="88" y="196" width="76" height="6" rx="3" fill="#9cc3ea" />
        <rect x="88" y="208" width="48" height="6" rx="3" fill="#d3e3f4" />
      </g>

      {/* びん */}
      <g>
        <rect x="206" y="118" width="58" height="106" rx="12" fill="#f7e7b6" stroke="#0b5cab" strokeWidth="3" />
        <rect x="214" y="98" width="42" height="24" rx="6" fill="#0b5cab" />
        <rect x="206" y="150" width="58" height="42" fill="#ffffff" stroke="#0b5cab" strokeWidth="3" />
        <rect x="216" y="161" width="38" height="6" rx="3" fill="#0b5cab" />
        <rect x="216" y="174" width="26" height="6" rx="3" fill="#9cc3ea" />
      </g>

      {/* 錠剤シート */}
      <g transform="rotate(-14 292 196)">
        <rect x="266" y="168" width="58" height="56" rx="8" fill="#ffffff" stroke="#0b5cab" strokeWidth="3" />
        <circle cx="283" cy="185" r="7" fill="#9cc3ea" />
        <circle cx="307" cy="185" r="7" fill="#9cc3ea" />
        <circle cx="283" cy="207" r="7" fill="#9cc3ea" />
        <circle cx="307" cy="207" r="7" fill="#f3cf72" />
      </g>

      {/* カプセル */}
      <g transform="rotate(-32 52 206)">
        <rect x="26" y="196" width="52" height="22" rx="11" fill="#ffffff" stroke="#0b5cab" strokeWidth="3" />
        <path d="M52 196h15a11 11 0 0 1 0 22H52z" fill="#f3cf72" stroke="#0b5cab" strokeWidth="3" />
      </g>

      {/* 虫めがね */}
      <g>
        <circle cx="196" cy="72" r="34" fill="#ffffff" fillOpacity=".75" stroke="#0b5cab" strokeWidth="6" />
        <path d="M221 97l26 26" stroke="#0b5cab" strokeWidth="10" strokeLinecap="round" />
        <rect x="180" y="60" width="32" height="7" rx="3.5" fill="#0b5cab" />
        <rect x="180" y="74" width="22" height="7" rx="3.5" fill="#9cc3ea" />
      </g>
    </svg>
  );
}

// 症状の丸の色。赤は警告用なので使わない。青・黄・緑・紫の4色を順番に使う。
const TONES = [
  { bg: '#dbe9f8', fg: '#0b5cab' },
  { bg: '#fbefc9', fg: '#7a5200' },
  { bg: '#dcefe3', fg: '#1f5a40' },
  { bg: '#efe3f2', fg: '#6b3a78' },
] as const;

/** 症状の分類の絵: 色つきの丸の中に線の絵 */
export function SymptomArt({ icon, index, size = 64 }: { icon: string; index: number; size?: number }) {
  const t = TONES[index % TONES.length];
  return (
    <span
      className="flex flex-none items-center justify-center rounded-full"
      style={{ width: size, height: size, backgroundColor: t.bg, color: t.fg }}
      aria-hidden="true"
    >
      <Icon name={icon} size={Math.round(size * 0.66)} />
    </span>
  );
}
