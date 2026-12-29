import Link from 'next/link';
import type { Metadata } from 'next';
import { getAllSymptoms } from '@/lib/medicines';
import { SYMPTOM_GROUPS } from '@/lib/symptom-groups';
import { Breadcrumb } from '@/components/layout/Breadcrumb';
import { SymptomPicker } from './SymptomPicker';
import { buildMetadata } from '@/lib/seo';
import { Icon } from '@/components/icons/Icon';
import { resolveSymptomCategories } from '@/lib/symptom-categories';

export const metadata: Metadata = buildMetadata({
  title: '症状から市販薬を探す|症状別の選び方ガイド',
  description:
    '頭痛・胃痛・花粉症など、症状から市販薬を探せます。成分別・リスク区分別の比較付き。',
  path: '/symptoms/',
});

export default function SymptomsIndexPage() {
  const symptoms = getAllSymptoms();
  const symSet = new Set(symptoms.map((s) => s.name));
  const countMap = new Map(symptoms.map((s) => [s.name, s.medicineIds.length]));
  const slugMap = new Map(symptoms.map((s) => [s.name, s.slug]));

  // グループ → 実在する症状だけに絞ったプルダウン用データ
  const groups = SYMPTOM_GROUPS.map((g) => ({
    group: g.group,
    symptoms: g.symptoms
      .filter((s) => symSet.has(s))
      .map((s) => ({
        name: s,
        slug: slugMap.get(s)!,
        count: countMap.get(s) || 0,
      })),
  })).filter((g) => g.symptoms.length > 0);

  // 悩み・体の部位別の10分類（トップページの絵つきボタンと同じ並び）
  const categories = resolveSymptomCategories(symptoms).filter((c) => c.symptoms.length > 0);

  return (
    <div className="container-narrow py-6 md:py-10">
      <Breadcrumb
        items={[{ name: 'ホーム', href: '/' }, { name: '症状から探す' }]}
      />

      <header className="mb-6">
        <h1 className="mb-2 text-[26px] font-bold leading-snug text-brand-ink md:text-4xl">
          症状から市販薬を探す
        </h1>
        <p className="text-base text-gray-700 md:text-lg">
          困っている症状を選ぶと、その症状に使える市販薬の一覧が開きます。
        </p>
      </header>

      {/* ===== 分類へ飛ぶ（スマホで下まで探さなくてよいように） ===== */}
      <nav aria-label="症状の分類" className="mb-8">
        <ul className="grid grid-cols-2 gap-2 sm:grid-cols-3 md:grid-cols-5">
          {categories.map((c) => (
            <li key={c.id}>
              <a
                href={`#cat-${c.id}`}
                className="flex min-h-[52px] items-center gap-2 rounded-xl border border-gray-300 bg-white px-2.5 py-2 text-[15px] font-bold text-brand-ink hover:border-brand hover:bg-brand-light sm:px-3 sm:text-base"
              >
                <Icon name={c.icon} size={24} className="text-brand" />
                <span className="leading-tight">{c.label}</span>
              </a>
            </li>
          ))}
        </ul>
      </nav>

      {/* ===== 症状の一覧（悩み・体の部位別） ===== */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        {categories.map((c) => (
          <section key={c.id} id={`cat-${c.id}`} className="panel scroll-mt-20" aria-labelledby={`cat-h-${c.id}`}>
            <h2 id={`cat-h-${c.id}`} className="flex items-center gap-3 text-xl font-bold text-brand-ink md:text-[22px]">
              <span className="flex flex-none rounded-xl bg-brand-light p-2 text-brand">
                <Icon name={c.icon} size={32} />
              </span>
              {c.label}
            </h2>
            <ul className="mt-3">
              {c.symptoms.map((s) => (
                <li key={s.slug} className="border-t border-gray-200">
                  <Link
                    href={`/symptoms/${s.slug}/`}
                    className="flex min-h-[52px] items-center justify-between gap-3 py-2 hover:text-brand"
                  >
                    <span className="text-lg font-bold text-brand">{s.name}</span>
                    <span className="flex items-center gap-3 text-base text-gray-600">
                      {s.count.toLocaleString('ja-JP')}品
                      <span className="text-xl text-brand" aria-hidden="true">
                        ›
                      </span>
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>

      {/* ===== 質問に答えて探す（画面を占めすぎない大きさに） ===== */}
      <section className="mt-8 flex flex-col gap-4 rounded-2xl border border-gray-300 bg-white p-5 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-center gap-4">
          <span className="flex flex-none rounded-xl bg-brand-light p-2 text-brand">
            <Icon name="shitsumon" size={36} />
          </span>
          <div>
            <h2 className="text-xl font-bold text-brand-ink">質問に答えて薬を探す</h2>
            <p className="text-base text-gray-700">
              「どこが・いつから・どんなふうに」に答えると、候補を絞り込みます。1〜2分・登録不要。
            </p>
          </div>
        </div>
        <Link href="/akinator/" className="btn-primary min-h-[52px] flex-none px-6 text-lg">
          質問を始める
        </Link>
      </section>

      {/* ===== サブ: 症状を直接選ぶ ===== */}
      <section className="mt-8 rounded-2xl border border-gray-200 bg-white p-5 md:p-6">
        <h2 className="mb-1 text-xl font-bold text-brand-ink">
          ほかの症状を探す
        </h2>
        <p className="mb-4 text-base text-gray-700">
          部位・種類を選ぶと、その症状に適応のある市販薬一覧へ移動します。
        </p>
        <SymptomPicker groups={groups} />
      </section>

      {/* 免責 */}
      <aside className="mt-10 rounded bg-gray-50 p-4 text-xs leading-relaxed text-gray-600">
        <p>
          本ページは受診の代替を目的としたものではありません。症状が長引く場合や強い場合は、医師・薬剤師にご相談ください。
        </p>
      </aside>
    </div>
  );
}
