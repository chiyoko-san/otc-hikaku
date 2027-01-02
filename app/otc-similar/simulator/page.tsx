import type { Metadata } from 'next';
import Link from 'next/link';
import { Breadcrumb } from '@/components/layout/Breadcrumb';
import { Suspense } from 'react';
import { buildMetadata, buildBreadcrumbJsonLd } from '@/lib/seo';
import { OTC_SIMILAR_PATHS } from '@/lib/otc-similar-data';
import { getSlimItems, getYakkaDateLabel } from '@/lib/otc-similar-items';
import Simulator from './Simulator';

// 配置先: app/otc-similar/simulator/page.tsx  →  /otc-similar/simulator/
// 薬の名前（または成分名）で探して、数量と負担割合を選ぶと「これまで／これから／増える額」が出る。
// ?item=<薬価基準コード> で最初の薬を指定できる（薬価表の「自分の量で」ボタンから）。

export const metadata: Metadata = buildMetadata({
  title: '上乗せ料金シミュレーター｜自分の処方薬でいくら増えるか計算',
  description:
    'ロキソニン・アレグラ・ヒルドイドなど、2027年3月からのOTC類似薬「上乗せ料金」で自分の薬代がいくら増えるかを計算。薬の名前か成分名で探し、数量と負担割合（1〜3割）を選ぶだけ。薬価は厚生労働省の公開データ。',
  path: OTC_SIMILAR_PATHS.simulator,
  ogImageRoute: true,
});

export default function SimulatorPage() {
  const items = getSlimItems();
  const dateLabel = getYakkaDateLabel();
  const breadcrumb = buildBreadcrumbJsonLd([
    { name: 'ホーム', url: '/' },
    { name: '処方薬から探す', url: '/switch/' },
    { name: 'OTC類似薬の上乗せ料金', url: OTC_SIMILAR_PATHS.hub },
    { name: 'シミュレーター', url: OTC_SIMILAR_PATHS.simulator },
  ]);

  const crumbs = [
    { name: 'ホーム', href: '/' },
    { name: '上乗せ料金', href: OTC_SIMILAR_PATHS.hub },
    { name: 'シミュレーター' },
  ];

  return (
    <div className="mx-auto max-w-3xl px-5 py-6 text-lg leading-relaxed text-brand-ink md:px-6 md:py-10">
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(breadcrumb) }} />

      <Breadcrumb items={crumbs} />

      <h1 className="mt-2 text-2xl font-bold leading-snug md:text-4xl">
        上乗せ料金シミュレーター
        <span className="mt-2 block text-base font-normal text-gray-600 md:text-xl">自分の薬と量で、いくら増えるか計算します</span>
      </h1>
      <p className="mt-4 md:text-xl">
        薬の名前（お薬手帳や薬袋に書いてある名前）か成分名で探してください。「湿布」「花粉症」のような言葉でも探せます。
      </p>

      <Suspense fallback={<p className="mt-8 text-base md:text-lg">読み込み中…</p>}>
        <Simulator items={items} />
      </Suspense>

      <section className="mt-12 rounded-2xl border-l-4 border-amber-400 bg-amber-50 p-5">
        <p className="font-bold">この計算について</p>
        <ul className="mt-2 list-disc space-y-2 pl-6 text-base">
          <li>上乗せ額＝薬価×数量÷4。「これから」＝上乗せ額＋残りの薬代×負担割合。診察料・調剤料などは含みません。</li>
          <li>薬価は厚生労働省の薬価基準収載品目リスト（{dateLabel}時点）。対象の成分は厚生労働省の公表（77成分）によります。品目は厚生労働省の対象医薬品リスト（1,042品目）のとおりです。</li>
          <li>お子さん（18歳になる年度の末まで）、がんや指定難病の治療で使う方、入院中の方、検査・手術に伴って使う場合、医師が長期の使用が必要と判断した場合、妊娠中・授乳中の方が特定の薬を使う場合などは、上乗せ料金がかかりません。</li>
          <li>当サイトは市販薬への切替をすすめるものではありません。薬の変更は医師・薬剤師に相談してください。</li>
        </ul>
      </section>

      <p className="mt-8 text-base md:text-lg">
        制度の説明は<Link href={OTC_SIMILAR_PATHS.hub} className="font-bold text-brand-ink underline underline-offset-4">こちら</Link>。
        同じ成分の市販薬は<Link href={OTC_SIMILAR_PATHS.use} className="font-bold text-brand-ink underline underline-offset-4">用途で探す</Link>から。
      </p>
    </div>
  );
}
