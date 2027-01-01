import type { Metadata } from 'next';
import { getAllMedicines } from '@/lib/medicines';
import { CATEGORIES } from '@/lib/categories';
import Link from 'next/link';
import { MedicineBrowser } from '@/components/medicine/MedicineBrowser';
import { FindByLinks } from '@/components/medicine/FindByLinks';
import { buildMetadata } from '@/lib/seo';

export const metadata: Metadata = buildMetadata({
  title: '市販薬を成分・リスク区分で比較',
  description:
    '市販薬(OTC医薬品)1万品以上をPMDA公開情報から成分・症状・リスク区分で比較。広告・案件なしの中立情報サイトです。',
  path: '/',
});

export default function HomePage() {
  const all = getAllMedicines();

  // カテゴリ別の件数(絞り込みプルダウンで使用)
  const byCategory = new Map<string, number>();
  for (const m of all) {
    byCategory.set(m.cat, (byCategory.get(m.cat) || 0) + 1);
  }

  // 件数の多いカテゴリから並べる
  const sortedCats = CATEGORIES.filter((c) => byCategory.has(c.id)).sort(
    (a, b) => (byCategory.get(b.id) || 0) - (byCategory.get(a.id) || 0)
  );

  return (
    <div className="container-wide py-6 md:py-10">
      {/* トップページなのでパンくずは出さない(自分自身へのパンくずは誤り) */}

      <header className="mb-5">
        <h1 className="text-3xl font-extrabold tracking-tight text-brand-ink md:text-4xl">市販薬を探す</h1>
        <p className="mt-2 text-base leading-relaxed text-gray-700 md:text-lg">
          {all.length.toLocaleString()}品から、名前・症状・リスク区分でしぼり込めます。名前の頭文字から探すなら
          <Link href="/medicines/index/" className="mx-1 font-bold text-brand-ink underline underline-offset-4">50音順の一覧</Link>
          へ。
        </p>
      </header>

      {/* 検索・絞り込み。条件を入れると結果がここに表示される */}
      <MedicineBrowser
        categories={sortedCats.map((c) => ({
          id: c.id,
          label: c.label,
          count: byCategory.get(c.id) || 0,
        }))}
      >
        {/* 未検索時の案内 */}
        <section className="rounded-2xl border border-gray-300 bg-white p-5 md:p-7">
          <h2 className="text-xl font-bold text-brand-ink">ほかの探し方</h2>
          <p className="mb-4 mt-1 text-base text-gray-700">
            上で名前を入れるか条件を選ぶと、ここに結果が出ます。
          </p>

          <FindByLinks />
        </section>
      </MedicineBrowser>
    </div>
  );
}
