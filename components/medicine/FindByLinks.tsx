import Link from 'next/link';

const LINKS = [
  {
    href: '/switch/',
    title: '処方薬から探す',
    desc: 'アレグラ・ロキソニン・ガスターなど、処方薬と同じ成分の市販薬',
  },
  {
    href: '/symptoms/',
    title: '症状から探す',
    desc: '頭痛・胃痛・鼻水など、悩んでいる症状から絞り込む',
  },
  {
    href: '/ingredients/',
    title: '成分から探す',
    desc: '有効成分の名前から、それを含む市販薬を一覧で確認する',
  },
] as const;

/**
 * 「別の切り口から探す」導線カード3枚。
 * トップ(/)と薬品一覧(/medicines/)で同じ意匠にするため共通化。
 */
export function FindByLinks() {
  return (
    <div className="grid grid-cols-1 gap-3 text-left sm:grid-cols-3">
      {LINKS.map((l) => (
        <Link
          key={l.href}
          href={l.href}
          className="flex min-h-[56px] flex-col justify-center rounded-xl border border-gray-300 p-4 transition hover:border-brand hover:bg-brand-light"
        >
          <span className="mb-1 block text-lg font-bold text-brand-ink">
            {l.title}
          </span>
          <span className="block text-sm leading-relaxed text-gray-700">
            {l.desc}
          </span>
        </Link>
      ))}
    </div>
  );
}
