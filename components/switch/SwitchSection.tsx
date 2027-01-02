import type { ReactNode } from 'react';
import { SWITCH_BAND, SWITCH_TRIAL } from '@/lib/design-trial';
import { Icon } from '@/components/icons/Icon';

// 配置先: components/switch/SwitchSection.tsx
//
// 2027-01-02 処方薬ページ（/switch/○○/）の区切りの試し版。
// 「家族に送る」「同じ成分の市販薬」「ほかの成分が加わった市販薬」「薬価・上乗せ料金」が
// 同じ色・同じ形で、中身まで同じに見える、という指摘への対応。
// 3つの試し版は lib/design-trial.ts の SWITCH_TRIAL の値だけが違う。
//   a: 帯で分ける   … 区切りごとに地の色を変える（白・うす紫・うす灰・うす緑）＋丸い絵
//   b: 札つきの箱   … 区切りごとに、色つきの見出し帯がついた箱に入れる
//   c: 青のまま形で … 色は青と灰だけ。見出しの上の札と、線・点線の形で分ける
//   d: 並べ方で分ける … 色も飾りも足さない。中身の並べ方を変える（同じ成分＝カード／ほかの成分入り＝1つの箱に行で並べる／
//      薬価＝表／家族に送る＝小さく1段）。区切りは細い線と、見出しの上の小さい灰色の字だけ
//   e: d の並べ方のまま、囲みをやめて、区切りごとに画面の端から端まで地の色を変える（白・うすい青・うすい灰）
// 見出しの文言・id・中身は変えない。赤は使わない（赤は注意書きだけ）。

export type SectionKind = 'otc' | 'combo' | 'money' | 'share' | 'info';

type Look = {
  label: string;
  icon: string | null;
  band: string; // a: 帯の地
  solid: string; // 丸い絵・見出し帯の地（白い字をのせる）
  text: string; // 札の字
  soft: string; // 札の地
  border: string; // b: 箱の枠
};

const LOOK: Record<SectionKind, Look> = {
  otc: {
    label: '市販薬｜同じ成分',
    icon: 'hako',
    band: 'bg-white',
    solid: 'bg-brand text-white',
    text: 'text-brand',
    soft: 'bg-brand-light',
    border: 'border-brand',
  },
  combo: {
    label: '市販薬｜ほかの成分入り',
    icon: 'capsule',
    band: 'bg-violet-50',
    solid: 'bg-violet-700 text-white',
    text: 'text-violet-800',
    soft: 'bg-violet-100',
    border: 'border-violet-700',
  },
  money: {
    label: '病院の薬のお金',
    icon: 'en',
    band: 'bg-slate-200/70',
    solid: 'bg-slate-700 text-white',
    text: 'text-slate-700',
    soft: 'bg-slate-200',
    border: 'border-slate-700',
  },
  share: {
    label: '家族に知らせる',
    icon: null,
    band: 'bg-emerald-50',
    solid: 'bg-emerald-700 text-white',
    text: 'text-emerald-800',
    soft: 'bg-emerald-100',
    border: 'border-emerald-700',
  },
  info: {
    label: '',
    icon: null,
    band: '',
    solid: 'bg-gray-100 text-brand-ink',
    text: 'text-gray-700',
    soft: 'bg-gray-100',
    border: 'border-gray-300',
  },
};

/** 試し版e の帯の色。lib/design-trial.ts の SWITCH_BAND で選ぶ。どれも淡い色だけ（字の色は変えない）
 *  0: 青と灰（最初の案）／1: 青の濃淡／2: 生成り（あたたかい灰）／3: 生成り＋青（送る＝生成り、ほかの成分入り＝青） */
const BANDS: Record<0 | 1 | 2 | 3, Record<Exclude<SectionKind, 'info'>, string>> = {
  0: { share: '#e8f1fb', otc: '#ffffff', combo: '#e9edf2', money: '#ffffff' },
  1: { share: '#d9e8f8', otc: '#ffffff', combo: '#edf3fa', money: '#ffffff' },
  2: { share: '#f3ede0', otc: '#ffffff', combo: '#f0eee9', money: '#ffffff' },
  3: { share: '#f3ede0', otc: '#ffffff', combo: '#e8f1fb', money: '#eceff3' },
};

/** 「送る」の絵（紙ひこうき）。アイコン集に無いのでここに置く */
function SendIcon({ size }: { size: number }) {
  return (
    <svg
      viewBox="0 0 48 48"
      width={size}
      height={size}
      fill="none"
      stroke="currentColor"
      strokeWidth={2.6}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
      className="flex-none"
    >
      <path d="M42 6 4 21l15 6 6 15L42 6Z" />
      <path d="M19 27 42 6" />
    </svg>
  );
}

function KindIcon({ kind, size }: { kind: SectionKind; size: number }) {
  const look = LOOK[kind];
  if (kind === 'share') return <SendIcon size={size} />;
  if (!look.icon) return null;
  return <Icon name={look.icon} size={size} />;
}

export function SwitchSection({
  kind,
  id,
  title,
  children,
}: {
  kind: SectionKind;
  id?: string;
  /** 見出し。家族に送る箱（中に見出しを持つ）は省く */
  title?: ReactNode;
  children: ReactNode;
}) {
  const look = LOOK[kind];
  const v = SWITCH_TRIAL;

  /* ── a: 帯で分ける ── */
  if (v === 'a') {
    if (kind === 'info') {
      return (
        <section className="py-8">
          {title && (
            <h2 id={id} className="mb-4 border-l-4 border-gray-400 pl-3 text-xl font-bold md:text-2xl">
              {title}
            </h2>
          )}
          {children}
        </section>
      );
    }
    return (
      <section className={`-mx-5 px-5 py-8 md:-mx-6 md:rounded-3xl md:px-6 ${look.band}`}>
        <div className="mb-4 flex items-center gap-3">
          <span className={`flex h-12 w-12 flex-none items-center justify-center rounded-full ${look.solid}`}>
            <KindIcon kind={kind} size={28} />
          </span>
          <div className="min-w-0">
            <p className={`text-sm font-bold ${look.text}`}>{look.label}</p>
            {title && (
              <h2 id={id} className="text-xl font-bold leading-snug md:text-2xl">
                {title}
              </h2>
            )}
          </div>
        </div>
        {children}
      </section>
    );
  }

  /* ── b: 札つきの箱 ── */
  if (v === 'b') {
    return (
      <section className={`mb-8 overflow-hidden rounded-2xl border-2 bg-white ${look.border}`}>
        <div className={`flex items-center gap-3 px-4 py-3 ${look.solid}`}>
          <KindIcon kind={kind} size={28} />
          <div className="min-w-0">
            {look.label && <p className="text-sm font-bold opacity-90">{look.label}</p>}
            {title && (
              <h2 id={id} className="text-lg font-bold leading-snug md:text-xl">
                {title}
              </h2>
            )}
          </div>
        </div>
        <div className="p-3 md:p-5">{children}</div>
      </section>
    );
  }

  /* ── c: 青のまま、形で分ける ── */
  if (v === 'c') {
    const chip =
      kind === 'otc'
        ? 'bg-brand text-white'
        : kind === 'combo'
          ? 'border-2 border-brand bg-white text-brand'
          : kind === 'money'
            ? 'bg-gray-700 text-white'
            : kind === 'share'
              ? 'border-2 border-dashed border-gray-500 bg-white text-gray-800'
              : '';
    return (
      <section className="mb-10 border-t-2 border-gray-300 pt-6">
        {look.label && (
          <p className={`mb-2 inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-sm font-bold ${chip}`}>
            <KindIcon kind={kind} size={18} />
            {look.label}
          </p>
        )}
        {title && (
          <h2 id={id} className="mb-4 text-xl font-bold leading-snug md:text-2xl">
            {title}
          </h2>
        )}
        <div className={kind === 'combo' ? 'border-l-4 border-dotted border-brand pl-3' : ''}>{children}</div>
      </section>
    );
  }

  /* ── e: 全幅の帯。囲まずに、区切りごとに地の色を端から端まで変える（色は白・うすい青・うすい灰だけ） ── */
  if (v === 'e') {
    const color = kind === 'info' ? null : BANDS[SWITCH_BAND][kind];
    // 画面の端まで色を伸ばす（横スクロールを出さない書き方）
    const band = color
      ? { backgroundColor: color, boxShadow: `0 0 0 100vmax ${color}`, clipPath: 'inset(0 -100vmax)' }
      : undefined;
    return (
      <section className={kind === 'share' ? 'py-6' : 'py-8'} style={band}>
        {look.label && kind !== 'share' && <p className="mb-1 text-sm font-bold text-gray-600">{look.label}</p>}
        {title && (
          <h2 id={id} className="mb-4 text-xl font-bold leading-snug md:text-2xl">
            {title}
          </h2>
        )}
        {children}
      </section>
    );
  }

  /* ── d: 並べ方で分ける（色・飾りは足さない） ── */
  if (v === 'd') {
    if (kind === 'share') return <section className="mb-10">{children}</section>;
    return (
      <section className="mb-10 border-t border-gray-300 pt-6">
        {look.label && <p className="mb-1 text-sm font-bold text-gray-600">{look.label}</p>}
        {title && (
          <h2 id={id} className="mb-4 text-xl font-bold leading-snug md:text-2xl">
            {title}
          </h2>
        )}
        {children}
      </section>
    );
  }

  /* 試し版なし（今の形） */
  return (
    <section className="mb-10">
      {title && (
        <h2 id={id} className="mb-4 border-l-4 border-brand pl-3 text-xl font-bold md:text-2xl">
          {title}
        </h2>
      )}
      {children}
    </section>
  );
}
