import { notFound } from 'next/navigation';
import Link from 'next/link';
import type { Metadata } from 'next';
import {
  getAllMedicines,
  getMedicineBySlug,
  getSimilarMedicinesWithReason,
  INGREDIENT_DICT,
} from '@/lib/medicines';
import { findSwitchDrugsForMedicine } from '@/lib/switch-data';
import { getAllIngredients } from '@/lib/medicines';
import { getAllSymptoms } from '@/lib/medicines';
import { getDamageReportCountByMedicineId } from '@/lib/supabase/damage-reports';
import { getCategoryLabel } from '@/lib/categories';
import { normalizeIngredientName } from '@/lib/slug';
import { isIndexableMedicine } from '@/lib/indexable';
import { getPeerMedicines } from '@/lib/medicine-links';
import { symptomIconKey } from '@/lib/icon-map';
import { Icon } from '@/components/icons/Icon';
import { buildMedicineDescription, buildMedicineTitle, isDrowsyMedicine } from '@/lib/medicine-seo';
import { findOtcSimilarForIngredients } from '@/lib/otc-similar-77';
import { getRepresentativeItems, unitLabel, yen } from '@/lib/otc-similar-items';
import { pickRelatedColumns, columnHref } from '@/lib/related-columns';
import {
  normalizeDosageForm,
  DOSAGE_FORM_LABELS,
  type DosageFormKey,
} from '@/lib/dosageForm';
import { Breadcrumb } from '@/components/layout/Breadcrumb';
import { ShareCard } from '@/components/ShareCard';
import { JsonLd } from '@/components/layout/JsonLd';
import {
  buildMetadata,
  buildDrugJsonLd,
  buildBreadcrumbJsonLd,
  buildFaqJsonLd,
  SITE_URL,
} from '@/lib/seo';

// ISR: 1日に1回再生成
export const revalidate = 86400;

// 一覧に無いページもアクセス時に生成する
export const dynamicParams = true;

// ビルド時に作るのは掲載内容が揃っている製品のみ。
// 残りは初回アクセス時に生成され、以後キャッシュされる
export async function generateStaticParams() {
  const enriched = getAllMedicines();
  const priority = enriched.filter(isIndexableMedicine).slice(0, 800);
  return priority.map((m) => ({ slug: m.slug }));
}

type Props = { params: { slug: string } };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const med = getMedicineBySlug(params.slug);
  if (!med) return { title: '薬品が見つかりません' };

  // 2026-11-01: 検索語（効果・成分・眠くなる・違い）に答える形に変更。組み立ては lib/medicine-seo.ts
  const titleBase = buildMedicineTitle(med);
  const desc = buildMedicineDescription(med);

  const meta = buildMetadata({
    title: titleBase,
    description: desc,
    path: `/medicines/${med.slug}/`,
    type: 'article',
  });

  // 成分・効能が未整備のページは検索結果に出さない。
  // follow は残すので、内部リンク経由のクロール自体は継続される。
  if (!isIndexableMedicine(med)) {
    return {
      ...meta,
      robots: {
        index: false,
        follow: true,
        googleBot: { index: false, follow: true },
      },
    };
  }

  return meta;
}

function riskLabel(risk: number, itype?: string): string {
  if (itype === 'functional') return '機能性表示食品';
  if (itype === 'designated_quasi') return '指定医薬部外品';
  if (itype === 'quasi') return '医薬部外品';
  if (risk === 1) return '第1類医薬品';
  if (risk === 2) return '第2類医薬品';
  if (risk === 2.5) return '指定第2類医薬品';
  if (risk === 3) return '第3類医薬品';
  return '分類不明';
}

function riskDescription(risk: number, itype?: string): string {
  if (itype === 'functional')
    return '事業者の責任で機能性が表示された食品(医薬品ではありません)';
  if (itype === 'designated_quasi')
    return '指定医薬部外品。かつて医薬品だった成分を含み、コンビニ等でも購入できる区分です';
  if (itype === 'quasi')
    return '医薬部外品。医薬品より作用が緩和な製品です';
  if (risk === 1) return '購入時に薬剤師への相談が必要です';
  if (risk === 2) return '登録販売者または薬剤師が説明義務のある薬です';
  if (risk === 2.5) return '指定第2類。薬剤師・登録販売者による情報提供の努力義務があります';
  if (risk === 3) return '比較的リスクが低いとされる区分の医薬品です';
  return '';
}

function riskClass(risk: number, itype?: string): string {
  if (itype === 'functional') return 'risk-functional';
  if (itype === 'designated_quasi') return 'risk-dquasi';
  if (itype === 'quasi') return 'risk-quasi';
  if (risk === 1) return 'risk-1';
  if (risk === 2) return 'risk-2';
  if (risk === 2.5) return 'risk-2-5';
  if (risk === 3) return 'risk-3';
  return 'risk-none';
}

export default async function MedicineDetailPage({ params }: Props) {
  const med = getMedicineBySlug(params.slug);
  if (!med) notFound();

  // 掲載内容が揃っているか。noindex 判定と表示内容の両方で使う
  const indexable = isIndexableMedicine(med);

  // ===== 類似薬を剤形で振り分ける =====
  // 点眼薬と内服薬が同じ成分を含んでいても、配合量を直接比較しても意味がないため、
  // 比較表は同一剤形のみで構成し、他剤形はリンク一覧として別途案内する。
  const formOf = (m: { name: string; cat?: string | null }): DosageFormKey =>
    normalizeDosageForm(m.name, m.cat ?? null, (m as { form?: string | null }).form ?? null);

  const baseForm = formOf(med);
  // 剤形で絞り込む分、候補は多めに取得する
  const similarAll = getSimilarMedicinesWithReason(med, 40);

  // 自分の剤形が判定できない製品では従来通り全件を対象にする(空表を出さないため)
  const similar =
    baseForm === 'other'
      ? similarAll.slice(0, 6)
      : similarAll.filter((s) => formOf(s.med) === baseForm).slice(0, 6);

  // 他剤形にある同成分の製品(剤形ごとにグループ化)
  const otherFormGroups =
    baseForm === 'other'
      ? []
      : (() => {
          const map = new Map<DosageFormKey, typeof similarAll>();
          for (const s of similarAll) {
            if (!s.sameIngredient) continue;
            const f = formOf(s.med);
            if (f === baseForm || f === 'other') continue;
            const list = map.get(f) || [];
            if (list.length >= 6) continue;
            map.set(f, [...list, s]);
          }
          return [...map.entries()];
        })();

  // ===== 成分量比較マトリクス用データ =====
  // 列: この薬 + 類似5製品 / 行: 出現順のユニーク成分(この薬の成分を先頭に)
  const compareCols = [
    { med, relation: null as null | boolean },
    ...similar.slice(0, 5).map((s) => ({ med: s.med, relation: s.sameIngredient })),
  ];
  const ingRowSeen = new Set<string>();
  const ingRows: string[] = [];
  for (const col of compareCols) {
    for (const ing of col.med.ings || []) {
      const n = normalizeIngredientName(ing);
      if (!ingRowSeen.has(n)) {
        ingRowSeen.add(n);
        ingRows.push(n);
      }
    }
  }
  const ingRowsCapped = ingRows.slice(0, 14);
  const amountOf = (m: typeof med, norm: string): string | null => {
    const hit = (m.ings || []).find(
      (i) => normalizeIngredientName(i) === norm
    );
    if (!hit) return null;
    const mm = hit.match(/[(（]([^)）]+)[)）]/);
    return mm ? mm[1] : '配合';
  };
  // ===== あわせて見られている薬（薬ページ同士を均等につなぐ。lib/medicine-links.ts） =====
  // 上の「類似薬品」「他の剤形」に出した薬は重ねない
  const peers = getPeerMedicines(med, 8, [
    ...similar.map((s) => s.med.id),
    ...otherFormGroups.flatMap(([, list]) => list.map((s) => s.med.id)),
  ]);

  const relatedSwitch = findSwitchDrugsForMedicine(med);
  const damageCount = await getDamageReportCountByMedicineId(med.id);

  // ===== 上乗せ料金（2027年3月〜）: この製品の成分が処方薬だと対象になるか =====
  const normIngs = (med.ings || []).map((i) => normalizeIngredientName(i));
  const feeIngredients = findOtcSimilarForIngredients(normIngs);
  const feeExamples = feeIngredients.map((ing) => ({
    ing,
    item: getRepresentativeItems(ing.no, 1)[0] ?? null,
  }));

  // ===== 関連コラム =====
  const relatedColumns = await pickRelatedColumns({
    ingredients: normIngs,
    keywords: [
      med.name,
      getCategoryLabel(med.cat),
      ...relatedSwitch.map((s) => s.rxName),
      ...(med.symptoms || []),
    ],
    limit: 3,
  });

  // 発売元(販売会社)。複数ある場合は「A / B」で入っている
  const sellers = (med.seller || '')
    .split('/')
    .map((s) => s.trim())
    .filter(Boolean)
    .filter((s) => s !== med.maker);

  // FAQ 構造化データ (リッチリザルト対策)
  const sameIngNames = similar
    .filter((s) => s.sameIngredient)
    .slice(0, 3)
    .map((s) => s.med.name);
  const faqs = [
    {
      q: `${med.name}は${riskLabel(med.risk, med.itype)}ですか?`,
      a: `${med.name}は${riskLabel(med.risk, med.itype)}です。${riskDescription(med.risk, med.itype)}。`,
    },
    {
      q: `${med.name}を飲むと眠くなりますか?`,
      a: isDrowsyMedicine(med)
        ? `${med.name}は眠くなる成分を含む製品です。服用後の車の運転や機械の操作はしないでください。`
        : `${med.name}には、眠くなる代表的な成分（抗ヒスタミン薬・鎮静成分・コデイン類）は含まれていません。ただし体質により眠気を感じる場合は運転を避けてください。`,
    },
    ...(sellers.length > 0
      ? [
          {
            q: `${med.name}はどこの製品ですか?`,
            a: `${med.name}は${med.maker}が製造販売し、${sellers.join('、')}が販売しています。`,
          },
        ]
      : []),
    ...(sameIngNames.length > 0
      ? [
          {
            q: `${med.name}と同じ成分の市販薬はありますか?`,
            a: `同じ有効成分を含む市販薬として${sameIngNames.join('、')}などがあります。含有量や剤形が異なる場合があるため、詳細は各製品ページをご確認ください。`,
          },
        ]
      : []),
    ...(feeIngredients.length > 0
      ? [
          {
            q: `${med.name}の成分は上乗せ料金(OTC類似薬の特別料金)の対象ですか?`,
            a: `${feeIngredients.map((i) => i.name).join('、')}は、病院で処方薬として受け取る場合に2027年3月から薬剤費の4分の1が上乗せされる対象成分です。市販薬として購入する場合は対象外です。`,
          },
        ]
      : []),
  ];

  // 成分と症状の slug マップを取得(リンク用)
  const allIngredients = getAllIngredients();
  const allSymptoms = getAllSymptoms();
  const ingSlugMap = new Map(
    allIngredients.map((i) => [i.name, i.slug])
  );
  const symSlugMap = new Map(allSymptoms.map((s) => [s.name, s.slug]));
  const firstIngNorm = normIngs[0];
  const firstIngSlug = firstIngNorm ? ingSlugMap.get(firstIngNorm) : undefined;

  const breadcrumbs = [
    { name: 'ホーム', href: '/' },
    { name: '薬品一覧', href: '/medicines/' },
    {
      name: getCategoryLabel(med.cat),
      href: `/categories/${med.cat}/`,
    },
    { name: med.name },
  ];

  return (
    <>
      <JsonLd data={buildDrugJsonLd(med)} />
      {/* 掲載内容が未整備のページでは FAQ 構造化データを出さない。
          中身のないページでリッチリザルトを狙うと品質評価を下げる要因になる */}
      {indexable && <JsonLd data={buildFaqJsonLd(faqs)} />}
      <JsonLd
        data={buildBreadcrumbJsonLd(
          breadcrumbs.map((b) => ({
            name: b.name,
            url: b.href || `/medicines/${med.slug}/`,
          }))
        )}
      />

      <article className="container-narrow py-6 md:py-10">
        <Breadcrumb items={breadcrumbs} />

        {/* タイトル */}
        <header className="mb-6">
          <h1 className="text-3xl font-bold leading-tight md:text-4xl">{med.name}</h1>
        </header>

        {/* この薬のまとめ（2026-12-30 UI・UX改善⑦）
            一覧のカードと同じ順（区分 → 使いみち → 主な成分 → メーカー）で、比べるときに見る項目を同じ位置に置く */}
        <section className="mb-8 rounded-2xl border border-gray-300 bg-white p-4 sm:p-5" aria-labelledby="summary-h">
          <h2 id="summary-h" className="mb-3 text-lg font-bold text-brand-ink">この薬のまとめ</h2>
          <dl className="divide-y divide-gray-200 text-base leading-relaxed">
            <div className="flex gap-3 py-2.5">
              <dt className="w-[5.5em] flex-none text-gray-600">リスク区分</dt>
              <dd className="min-w-0 flex-1">
                <span className={riskClass(med.risk, med.itype)}>{riskLabel(med.risk, med.itype)}</span>
                {riskDescription(med.risk, med.itype) && (
                  <span className="mt-1 block text-gray-800">{riskDescription(med.risk, med.itype)}</span>
                )}
              </dd>
            </div>
            <div className="flex gap-3 py-2.5">
              <dt className="w-[5.5em] flex-none text-gray-600">使いみち</dt>
              <dd className="min-w-0 flex-1 text-gray-900">
                {med.symptoms && med.symptoms.length > 0 ? med.symptoms.join('・') : getCategoryLabel(med.cat)}
              </dd>
            </div>
            {normIngs.length > 0 && (
              <div className="flex gap-3 py-2.5">
                <dt className="w-[5.5em] flex-none text-gray-600">主な成分</dt>
                <dd className="min-w-0 flex-1 break-words text-gray-900">
                  {normIngs.slice(0, 3).join('、')}
                  {normIngs.length > 3 && ` ほか${normIngs.length - 3}成分`}
                </dd>
              </div>
            )}
            {med.maker && (
              <div className="flex gap-3 py-2.5">
                <dt className="w-[5.5em] flex-none text-gray-600">製造販売元</dt>
                <dd className="min-w-0 flex-1 text-gray-900">{med.maker.replace(/^[／/]\s*/, '').replace(/\s*HTML$/, '')}</dd>
              </div>
            )}
            {sellers.length > 0 && (
              <div className="flex gap-3 py-2.5">
                <dt className="w-[5.5em] flex-none text-gray-600">発売元</dt>
                <dd className="min-w-0 flex-1 text-gray-900">{sellers.join(' / ')}</dd>
              </div>
            )}
            <div className="flex gap-3 py-2.5">
              <dt className="w-[5.5em] flex-none text-gray-600">薬の種類</dt>
              <dd className="min-w-0 flex-1">
                <Link href={`/categories/${med.cat}/`} className="font-bold text-brand-ink underline underline-offset-4">
                  {getCategoryLabel(med.cat)}
                </Link>
              </dd>
            </div>
          </dl>
        </section>

        {/* 使う前に確認すること（注意事項・要注意成分・眠気）。省かず、効能より前の目立つ位置に置く */}
        {(isDrowsyMedicine(med) || med.note || (med.warnIngs && med.warnIngs.length > 0)) && (
          <section className="mb-8" aria-labelledby="caution-h">
            <h2 id="caution-h" className="mb-3 border-l-4 border-alert pl-3 text-xl font-bold">
              使う前の注意事項
            </h2>
            <div className="space-y-3">
              {isDrowsyMedicine(med) && (
                <div className="callout-danger">
                  <div className="callout-title flex items-center gap-1.5">
                    <svg aria-hidden="true" className="h-5 w-5 flex-none" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                      <path d="M12 3 2 20h20L12 3z" />
                      <path d="M12 10v4M12 17.5v.01" />
                    </svg>
                    眠くなる成分が入っています
                  </div>
                  <p className="text-base">飲んだあとは、車の運転や機械の操作をしないでください。</p>
                </div>
              )}
              {med.note && (
                <div
                  className={
                    med.noteType === 'danger'
                      ? 'callout-danger'
                      : med.noteType === 'warn'
                      ? 'callout-warn'
                      : 'callout-tip'
                  }
                >
                  <div className="callout-title">
                    {riskLabel(med.risk, med.itype)} ー {riskDescription(med.risk, med.itype)}
                  </div>
                  <p className="text-base">{med.note}</p>
                </div>
              )}
              {med.warnIngs && med.warnIngs.length > 0 && (
                <div className="callout-warn">
                  <h3 className="callout-title">要注意成分</h3>
                  <ul className="list-disc space-y-1 pl-5 text-base">
                    {med.warnIngs.map((w, i) => (
                      <li key={i}>{w}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
            <p className="mt-3 text-base text-gray-700">
              ここに出ているのは要点です。使う前に、製品の添付文書（説明書）も必ずご確認ください。
            </p>
          </section>
        )}

        {/* 効能・効果 */}
        {med.effect && (
          <section className="mb-8">
            <h2 className="mb-3 border-l-4 border-brand pl-3 text-xl font-bold">
              効能・効果
            </h2>
            <p className="text-lg leading-relaxed text-gray-800">{med.effect}</p>
          </section>
        )}

        {/* 掲載内容が未整備の製品への注記 */}
        {!indexable && (
          <div className="callout-info mb-8">
            <div className="callout-title">基本情報のみ掲載しています</div>
            <p className="text-sm">
              この製品は成分・効能情報の整備を進めている段階です。使用にあたっては製品の添付文書をご確認ください。
              {med.pmda_url && '公式情報は下部のPMDAリンクからご覧いただけます。'}
            </p>
          </div>
        )}

        {/* 有効成分 */}
        {med.ings && med.ings.length > 0 && (
          <section className="mb-8">
            <h2 className="mb-3 border-l-4 border-brand pl-3 text-xl font-bold">
              有効成分
            </h2>
            {/* スマホ: 表だと「はたらき」が画面の外に切れるので、成分ごとに縦に並べる */}
            <ul className="space-y-2 md:hidden">
              {med.ings.map((ing, i) => {
                const norm = normalizeIngredientName(ing);
                const slug = ingSlugMap.get(norm);
                const amountMatch = ing.match(/[(（]([^)）]+)[)）]/);
                const desc =
                  INGREDIENT_DICT[norm] ||
                  INGREDIENT_DICT[ing.replace(/[(（][^)）]*[)）]/g, '').trim()] ||
                  '';
                return (
                  <li key={i} className="rounded-xl border border-gray-300 bg-white p-3">
                    <div className="flex items-baseline justify-between gap-3">
                      {slug ? (
                        <Link href={`/ingredients/${slug}/`} className="min-w-0 break-words text-lg font-bold text-brand-ink underline underline-offset-4">
                          {norm}
                        </Link>
                      ) : (
                        <span className="min-w-0 break-words text-lg font-bold text-brand-ink">{norm}</span>
                      )}
                      <span className="flex-none text-base text-gray-900">{amountMatch ? amountMatch[1] : '—'}</span>
                    </div>
                    {desc && <p className="mt-1 text-base leading-relaxed text-gray-700">{desc}</p>}
                  </li>
                );
              })}
            </ul>
            <div className="card-static hidden overflow-x-auto md:block">
              <table className="w-full min-w-[560px] border-collapse text-base">
                <thead>
                  <tr className="bg-brand-light/60 text-left text-brand-deep">
                    <th className="px-4 py-2.5 font-bold">成分名</th>
                    <th className="w-32 px-4 py-2.5 font-bold">分量</th>
                    <th className="px-4 py-2.5 font-bold">はたらき</th>
                  </tr>
                </thead>
                <tbody>
                  {med.ings.map((ing, i) => {
                    const norm = normalizeIngredientName(ing);
                    const slug = ingSlugMap.get(norm);
                    const amountMatch = ing.match(/[(（]([^)）]+)[)）]/);
                    const amount = amountMatch ? amountMatch[1] : '—';
                    const desc =
                      INGREDIENT_DICT[norm] ||
                      INGREDIENT_DICT[ing.replace(/[(（][^)）]*[)）]/g, '').trim()] ||
                      '—';
                    return (
                      <tr
                        key={i}
                        className="border-t border-gray-100 align-top"
                      >
                        <td className="px-4 py-2.5">
                          {slug ? (
                            <Link
                              href={`/ingredients/${slug}/`}
                              className="font-semibold text-brand-dark hover:underline"
                            >
                              {norm}
                            </Link>
                          ) : (
                            <span className="font-semibold text-brand-ink">
                              {norm}
                            </span>
                          )}
                        </td>
                        <td className="whitespace-nowrap px-4 py-2.5 text-gray-700">
                          {amount}
                        </td>
                        <td className="px-4 py-2.5 leading-relaxed text-gray-600">
                          {desc}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>
        )}

        {/* 上乗せ料金（2027年3月〜）: 処方薬だと対象になる成分 */}
        {feeIngredients.length > 0 && (
          <section className="panel mb-8">
            <div className="mb-3 flex flex-wrap items-center gap-2">
              <span className="inline-block rounded-md bg-brand-light px-2.5 py-1 text-sm font-bold text-brand-deep">
                2027年3月から
              </span>
              <h2 className="text-lg font-bold md:text-xl">
                病院で処方される同じ成分は「上乗せ料金」の対象
              </h2>
            </div>
            <p className="text-base leading-relaxed text-gray-800">
              この製品の成分（{feeIngredients.map((i) => i.name).join('、')}）は、
              病院で処方薬として受け取る場合、2027年3月から薬代の4分の1が上乗せされます。
              市販薬として買う場合は関係ありません。
            </p>
            {feeExamples.some((e) => e.item) && (
              <ul className="mt-3 space-y-1 text-base">
                {feeExamples.map(
                  (e) =>
                    e.item && (
                      <li key={e.ing.no} className="rounded-xl bg-gray-50 px-3 py-2">
                        処方薬の例：<strong>{e.item.name}</strong>
                        <span className="text-gray-700">
                          　薬価{yen(e.item.price)}／{unitLabel(e.item.spec)} →{' '}
                        </span>
                        <strong>上乗せ +{yen(e.item.surcharge)}／{unitLabel(e.item.spec)}</strong>
                      </li>
                    )
                )}
              </ul>
            )}
            <div className="mt-4 flex flex-wrap gap-2">
              <Link
                href="/otc-similar/simulator/"
                className="inline-flex min-h-[44px] items-center rounded-xl bg-brand px-4 py-2.5 text-base font-bold text-white"
              >
                自分の処方薬でいくら増える？
              </Link>
              <Link
                href="/otc-similar/photo/"
                className="inline-flex min-h-[44px] items-center rounded-xl border border-gray-300 bg-white px-4 py-2.5 text-base font-bold text-brand-ink"
              >
                お薬手帳を撮るだけ
              </Link>
              {feeIngredients.slice(0, 1).map((i) => (
                <Link
                  key={i.no}
                  href={`/otc-similar/use/${i.group}/#ing-${i.no}`}
                  className="inline-flex min-h-[44px] items-center rounded-xl border border-gray-300 bg-white px-4 py-2.5 text-base font-bold text-brand-ink"
                >
                  この成分の対象一覧
                </Link>
              ))}
            </div>
          </section>
        )}

        {/* 処方薬からの切替導線 */}
        {relatedSwitch.length > 0 && (
          <section className="hero-card mb-8">
            <h2 className="mb-2 text-lg font-bold text-brand-ink">
              処方薬からの切替をお考えの方へ
            </h2>
            <p className="mb-2 text-base text-gray-800">
              この製品は、処方薬
              {relatedSwitch.map((s) => `「${s.rxName}」`).join('')}
              と同じ系統の有効成分を含みます。処方薬との用量・剤形の違いはこちら:
            </p>
            <ul className="space-y-1">
              {relatedSwitch.map((s) => (
                <li key={s.slug}>
                  <Link
                    href={`/switch/${s.slug}/`}
                    className="inline-flex min-h-[44px] items-center text-base font-bold text-brand-ink underline underline-offset-4"
                  >
                    → {s.rxName}と同じ成分の市販薬を見る
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        )}

        {/* 適応症状 */}
        {med.symptoms && med.symptoms.length > 0 && (
          <section className="mb-8">
            <h2 className="mb-3 border-l-4 border-brand pl-3 text-xl font-bold">
              適応症状
            </h2>
            <div className="flex flex-wrap gap-2">
              {med.symptoms.map((s) => {
                const slug = symSlugMap.get(s);
                const icon = symptomIconKey(s);
                return slug ? (
                  <Link
                    key={s}
                    href={`/symptoms/${slug}/`}
                    className="chip inline-flex items-center gap-1.5 hover:border-brand"
                  >
                    {icon ? <Icon name={icon} size={20} className="text-brand" /> : '#'}
                    {s}
                  </Link>
                ) : (
                  <span key={s} className="chip">
                    #{s}
                  </span>
                );
              })}
            </div>
          </section>
        )}

        {/* 類似薬品(同じ剤形のみ) */}
        {similar.length > 0 && (
          <section className="mb-8">
            <h2 className="mb-1 border-l-4 border-brand pl-3 text-xl font-bold">
              類似薬品・同成分の代替
            </h2>
            {baseForm !== 'other' && (
              <p className="mb-3 pl-3 text-sm text-gray-500">
                {DOSAGE_FORM_LABELS[baseForm]}どうしで比較しています
              </p>
            )}
            {/* スマホ向け: 縦並びの一覧（表は md 以上で表示） */}
            <ul className="mb-3 space-y-2 md:hidden">
              {similar.slice(0, 5).map((sm) => (
                <li key={sm.med.id} className="rounded-lg border-2 border-gray-200 bg-white p-3">
                  <Link href={`/medicines/${sm.med.slug}/`} className="text-lg font-bold text-brand-dark underline">
                    {sm.med.name}
                  </Link>
                  <div className="mt-1 flex flex-wrap items-center gap-2 text-base">
                    <span className={sm.sameIngredient ? 'rounded bg-white px-1.5 py-0.5 text-sm font-semibold text-brand-deep ring-1 ring-brand' : 'rounded bg-white px-1.5 py-0.5 text-sm font-semibold text-gray-500 ring-1 ring-gray-300'}>
                      {sm.sameIngredient ? '同成分' : '同カテゴリ'}
                    </span>
                    <span className={riskClass(sm.med.risk, sm.med.itype)}>
                      {riskLabel(sm.med.risk, sm.med.itype).replace('医薬品', '').replace('分類不明', '区分未確認')}
                    </span>
                    {isDrowsyMedicine(sm.med) && <span className="text-sm text-risk-2x">眠気あり</span>}
                  </div>
                </li>
              ))}
            </ul>
            <p className="mb-2 text-base text-gray-600 md:hidden">成分ごとの配合量は、画面の広い端末（パソコン・タブレット）で表として表示されます。</p>
            <div className="card hidden overflow-x-auto md:block">
              <table className="w-full border-collapse text-base">
                <thead>
                  <tr className="bg-brand-light/60 text-brand-deep">
                    <th className="sticky left-0 z-10 min-w-[9rem] bg-brand-light px-3 py-2.5 text-left font-bold md:min-w-[11rem]">
                      成分(配合量)
                    </th>
                    {compareCols.map((col, i) => (
                      <th
                        key={col.med.id}
                        className={`min-w-[8rem] px-3 py-2.5 text-left align-top font-bold ${
                          i === 0 ? 'bg-brand-light' : ''
                        }`}
                      >
                        {i === 0 ? (
                          <span className="text-brand-ink">{col.med.name}</span>
                        ) : (
                          <Link
                            href={`/medicines/${col.med.slug}/`}
                            className="text-brand-dark hover:underline"
                          >
                            {col.med.name}
                          </Link>
                        )}
                        <span className="mt-1 block">
                          {i === 0 ? (
                            <span className="rounded bg-brand-dark px-1.5 py-0.5 text-xs font-semibold text-white">
                              この薬
                            </span>
                          ) : (
                            <span
                              className={`rounded px-1.5 py-0.5 text-xs font-semibold ${
                                col.relation
                                  ? 'bg-white text-brand-deep ring-1 ring-brand'
                                  : 'bg-white text-gray-500 ring-1 ring-gray-300'
                              }`}
                            >
                              {col.relation ? '同成分' : '同カテゴリ'}
                            </span>
                          )}
                        </span>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {/* メタ行: 区分・眠気 */}
                  <tr className="border-t border-gray-100">
                    <th className="sticky left-0 z-10 bg-white px-3 py-2 text-left font-semibold text-gray-600">
                      リスク区分
                    </th>
                    {compareCols.map((col, i) => (
                      <td
                        key={col.med.id}
                        className={`px-3 py-2 ${i === 0 ? 'bg-brand-light/30' : ''}`}
                      >
                        <span className={riskClass(col.med.risk, col.med.itype)}>
                          {riskLabel(col.med.risk, col.med.itype)
                            .replace('医薬品', '')
                            .replace('分類不明', '区分未確認')}
                        </span>
                      </td>
                    ))}
                  </tr>
                  <tr className="border-t border-gray-100">
                    <th className="sticky left-0 z-10 bg-white px-3 py-2 text-left font-semibold text-gray-600">
                      眠気成分
                    </th>
                    {compareCols.map((col, i) => (
                      <td
                        key={col.med.id}
                        className={`px-3 py-2 ${i === 0 ? 'bg-brand-light/30' : ''}`}
                      >
                        {isDrowsyMedicine(col.med) ? (
                          <span className="font-semibold text-risk-2x">あり</span>
                        ) : (
                          <span className="text-gray-500">なし</span>
                        )}
                      </td>
                    ))}
                  </tr>
                  {/* 成分行 */}
                  {ingRowsCapped.map((norm) => {
                    const inBase = amountOf(med, norm) !== null;
                    return (
                      <tr
                        key={norm}
                        className={`border-t border-gray-100 ${
                          inBase ? '' : 'bg-gray-50/60'
                        }`}
                      >
                        <th className="sticky left-0 z-10 max-w-[13rem] bg-white px-3 py-2 text-left align-top text-xs font-semibold leading-snug text-brand-ink">
                          {norm}
                        </th>
                        {compareCols.map((col, i) => {
                          const amt = amountOf(col.med, norm);
                          return (
                            <td
                              key={col.med.id}
                              className={`whitespace-nowrap px-3 py-2 align-top text-xs ${
                                i === 0 ? 'bg-brand-light/30' : ''
                              } ${amt ? 'font-semibold text-brand-ink' : 'text-gray-300'}`}
                            >
                              {amt || '—'}
                            </td>
                          );
                        })}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <p className="mt-2 text-xs text-gray-500">
              配合量は1回量・1日量など製品ごとに基準が異なる場合があります。
              {ingRows.length > ingRowsCapped.length &&
                `主要${ingRowsCapped.length}成分のみ表示しています。`}
              使用の可否は各製品ページと添付文書をご確認ください。
            </p>
            {firstIngSlug && (
              <p className="mt-3">
                <Link
                  href={`/ingredients/${firstIngSlug}/`}
                  className="text-base font-semibold text-brand-ink hover:underline"
                >
                  → {firstIngNorm}を含む市販薬をすべて見る
                </Link>
              </p>
            )}
          </section>
        )}

        {/* 他の剤形にある同成分の製品 */}
        {otherFormGroups.length > 0 && (
          <section className="mb-8">
            <h2 className="mb-1 border-l-4 border-brand pl-3 text-xl font-bold">
              同じ成分を含む他の剤形
            </h2>
            <p className="mb-3 pl-3 text-sm text-gray-500">
              剤形が異なるため配合量の直接比較はできません。用途が異なる点にご注意ください。
            </p>
            <div className="space-y-4">
              {otherFormGroups.map(([form, list]) => (
                <div key={form} className="card p-4">
                  <div className="mb-2 text-sm font-bold text-brand-deep">
                    {DOSAGE_FORM_LABELS[form]}
                  </div>
                  <ul className="space-y-1.5">
                    {list.map((s) => (
                      <li
                        key={s.med.id}
                        className="flex flex-wrap items-center gap-2 text-sm"
                      >
                        <Link
                          href={`/medicines/${s.med.slug}/`}
                          className="font-semibold text-brand-dark hover:underline"
                        >
                          {s.med.name}
                        </Link>
                        <span className={riskClass(s.med.risk, s.med.itype)}>
                          {riskLabel(s.med.risk, s.med.itype)
                            .replace('医薬品', '')
                            .replace('分類不明', '区分未確認')}
                        </span>
                        {s.med.maker && (
                          <span className="text-xs text-gray-500">
                            {s.med.maker}
                          </span>
                        )}
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
          </section>
        )}

        {/* あわせて見られている薬（同じ主成分・同じ分類。どの薬にも同じ数のリンクが届くよう輪でつなぐ） */}
        {peers && (
          <section className="mb-8">
            <h2 className="mb-3 border-l-4 border-brand pl-3 text-xl font-bold">
              {peers.label}
            </h2>
            <ul className="grid grid-cols-1 gap-2 md:grid-cols-2">
              {peers.items.map((p) => (
                <li key={p.id}>
                  <Link
                    href={`/medicines/${p.slug}/`}
                    className="card flex min-h-[56px] flex-wrap items-center gap-2 p-4 hover:border-brand"
                  >
                    <span className="text-base font-semibold text-brand-dark">
                      {p.name}
                    </span>
                    {riskLabel(p.risk, p.itype) !== '分類不明' && (
                      <span className={riskClass(p.risk, p.itype)}>
                        {riskLabel(p.risk, p.itype).replace('医薬品', '')}
                      </span>
                    )}
                    {p.maker && (
                      <span className="text-xs text-gray-500">{p.maker}</span>
                    )}
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        )}

        {/* 関連コラム */}
        {relatedColumns.length > 0 && (
          <section className="mb-8">
            <h2 className="mb-3 border-l-4 border-brand pl-3 text-xl font-bold">
              関連コラム
            </h2>
            <ul className="grid grid-cols-1 gap-3 md:grid-cols-3">
              {relatedColumns.map((c) => (
                <li key={c.id} className="card p-4">
                  <Link href={columnHref(c)} className="block hover:underline">
                    {c.tag && (
                      <span className="mb-1 inline-block rounded bg-brand-light px-2 py-0.5 text-xs text-brand-deep">
                        {c.tag}
                      </span>
                    )}
                    <span className="block text-base font-bold leading-snug text-brand-dark">
                      {c.title}
                    </span>
                    {c.summary && (
                      <span className="mt-1 block text-sm leading-relaxed text-gray-600">
                        {c.summary.length > 70 ? `${c.summary.slice(0, 70)}…` : c.summary}
                      </span>
                    )}
                  </Link>
                </li>
              ))}
            </ul>
            <p className="mt-3">
              <Link href="/columns/" className="text-base font-semibold text-brand-ink hover:underline">
                → コラム一覧を見る
              </Link>
            </p>
          </section>
        )}

        {/* 被害報告（折りたたみ・最下部） */}
        <details className="mb-8 rounded-xl border-2 border-gray-300 bg-white p-4">
          <summary className="cursor-pointer text-lg font-bold">
            この薬で困ったことがあった方へ（被害報告{damageCount > 0 ? `：${damageCount}件` : ''}）
          </summary>
          <div className="mt-3">
            {damageCount > 0 ? (
              <div className="rounded border border-red-200 bg-red-50 p-4">
                <p className="mb-2">
                  この薬品について、<strong>{damageCount}件</strong>
                  の被害報告が寄せられています。
                </p>
                <Link
                  href={`/damage-reports/?medicine=${encodeURIComponent(med.name)}`}
                  className="text-base text-red-700 underline"
                >
                  → 被害報告を見る
                </Link>
              </div>
            ) : (
              <p className="text-base text-gray-600">
                現在、この薬品に関する被害報告は登録されていません。
              </p>
            )}
            <div className="mt-3">
              <Link
                href="/damage-reports/submit/"
                className="btn-outline text-base"
              >
                被害を報告する
              </Link>
            </div>
          </div>
        </details>

        {/* 家族・薬剤師に見せる */}
        <ShareCard
          compact
          heading="家族や薬剤師に見せる"
          lead="薬の名前・分類・成分が入った文章です。「これ飲んで大丈夫？」の相談にそのまま使えます。"
          message={
            `【${med.name}】${riskLabel(med.risk, med.itype)}・${getCategoryLabel(med.cat)}\n` +
            `成分：${(med.ings || []).slice(0, 6).join('、')}${(med.ings || []).length > 6 ? ' ほか' : ''}` +
            (isDrowsyMedicine(med) ? '\n眠気あり・服用後の運転はできません' : '')
          }
          url={`${SITE_URL}/medicines/${med.slug}/`}
          xText={`${med.name}の成分と注意点を調べた。${(med.ings || []).slice(0, 3).join('、')}${(med.ings || []).length > 3 ? ' など' : ''}。市販薬${getAllMedicines().length.toLocaleString('ja-JP')}品を成分で比べられる。`}
          hashtags={['市販薬', 'クスリノコンパス']}
        />

        {/* PMDA リンク */}
        {med.pmda_url && (
          <section className="card-static mb-8 p-4">
            <h2 className="mb-2 text-sm font-bold">公式情報源</h2>
            <a
              href={med.pmda_url}
              target="_blank"
              rel="noopener noreferrer"
              className="text-sm text-brand hover:underline"
            >
              PMDA(医薬品医療機器総合機構)で詳細を見る ↗
            </a>
          </section>
        )}

        {/* 免責 */}
        <aside className="mt-12 rounded bg-gray-50 p-4 text-xs text-gray-600">
          <p>
            当ページの情報はPMDA公開情報を元に整理したものです。実際の服用・購入前には必ず添付文書・薬剤師への相談を行ってください。本サイトは医療行為の代替を目的としていません。
          </p>
        </aside>
      </article>
    </>
  );
}
