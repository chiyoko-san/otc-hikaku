import Link from 'next/link';
import type { ReactNode } from 'react';
import type { Medicine } from '@/types';
import {
  type SwitchDrug,
  type SwitchMonthly,
  getOtcCombosForSwitch,
  getOtcMatchesForSwitch,
  getOtcVariantsForSwitch,
  getSwitchMonthly,
  getSwitchSiblings,
} from '@/lib/switch-data';
import { GENERATED_SOURCE_LABEL } from '@/lib/switch-generated';
import { getCategoryLabel } from '@/lib/categories';
import { OTC_SIMILAR_META, getOtcSimilarByNo } from '@/lib/otc-similar-77';
import { OTC_SIMILAR_PATHS } from '@/lib/otc-similar-data';
import { getItemsByNo, getYakkaDateLabel, yen } from '@/lib/otc-similar-items';
import { pickRelatedColumns, columnHref } from '@/lib/related-columns';
import { SITE_URL, buildBreadcrumbJsonLd, buildFaqJsonLd } from '@/lib/seo';
import { Breadcrumb } from '@/components/layout/Breadcrumb';
import { JsonLd } from '@/components/layout/JsonLd';
import { MedicineCard, riskClass, riskLabel, whatFor } from '@/components/medicine/MedicineCard';
import { ShareCard } from '@/components/ShareCard';
import OtcSimilarPriceTable from '@/components/OtcSimilarPriceTable';
import { Icon } from '@/components/icons/Icon';
import { SwitchSection } from '@/components/switch/SwitchSection';
import { SWITCH_TRIAL } from '@/lib/design-trial';

/* ---- 答えの札（絵・問い・大きな答え・補足） ---- */
function AnswerTile({
  icon,
  question,
  children,
}: {
  icon: string;
  question: string;
  children: ReactNode;
}) {
  return (
    <div className="card-static flex h-full flex-col p-5">
      <div className="mb-3 flex items-center gap-3">
        <span className="flex flex-none rounded-xl bg-brand-light p-2 text-brand">
          <Icon name={icon} size={28} />
        </span>
        <h2 className="text-base font-bold text-gray-600">{question}</h2>
      </div>
      {children}
    </div>
  );
}

function AnswerBig({ children }: { children: ReactNode }) {
  return <p className="text-2xl font-extrabold leading-snug text-brand-ink md:text-3xl">{children}</p>;
}

function AnswerNote({ children }: { children: ReactNode }) {
  return <p className="mt-2 text-base leading-relaxed text-gray-700">{children}</p>;
}

function AnswerLink({ href, children }: { href: string; children: ReactNode }) {
  return (
    <p className="mt-auto pt-3">
      <a href={href} className="text-base font-bold text-brand-ink underline underline-offset-2">
        ↓ {children}
      </a>
    </p>
  );
}

/** 文章を「。」で1文ずつに分ける。かっこ（）の中の「。」では切らない */
function splitSentences(text: string): string[] {
  const out: string[] = [];
  let depth = 0;
  let cur = '';
  for (const ch of text) {
    cur += ch;
    if (ch === '（' || ch === '(') depth++;
    else if (ch === '）' || ch === ')') depth = Math.max(0, depth - 1);
    else if (ch === '。' && depth === 0) {
      if (cur.trim()) out.push(cur.trim());
      cur = '';
    }
  }
  if (cur.trim()) out.push(cur.trim());
  return Array.from(new Set(out));
}


// 配置先: components/switch/SwitchAnswerPage.tsx
//
// 2026-10 作り直し版の切替ページ（answer が入っている薬だけこちらで表示）。
// 検索意図「〇〇と同じ成分の市販薬・ネットで買える？・いくら上乗せ？」に、
// 冒頭1画面の「答えの箱」で4点まとめて答え、その下に根拠（一覧・区分・薬価・違い・FAQ）を置く。
// スマホの型: 緑1色（brand）、赤（alert）は「増える額」だけ、囲みは .panel、見出しサイズはCSSで固定。

type RiskInfo = { label: string; cls: string; short: string; detail: string };

/** 区分ごとの「ネットで買えるか」。一般用医薬品（第1〜3類）はいずれもネット販売可、要指導医薬品は不可 */
const RISK_INFO: Record<string, RiskInfo> = {
  '0': {
    label: '要指導医薬品',
    cls: 'risk-1',
    short: 'ネットでは買えません（薬局で薬剤師と対面）',
    detail:
      '要指導医薬品は、薬剤師が対面で説明してから販売する区分です。ネット通販では買えません。薬剤師のいる薬局・ドラッグストアの店頭で、本人が購入します。',
  },
  '1': {
    label: '第1類医薬品',
    cls: 'risk-1',
    short: 'ネットでも買えます（薬剤師の確認あり）',
    detail:
      'ドラッグストアでは薬剤師がいる時間帯に買えます。ネット通販でも買えますが、注文のあとに薬剤師からの情報提供（質問への回答）を受けてから発送されます。',
  },
  '2': {
    label: '第2類医薬品',
    cls: 'risk-2',
    short: 'ドラッグストアでもネットでも買えます',
    detail:
      'ドラッグストアの棚から選べるほか、薬局・ドラッグストアのネット通販でも普通に買えます。薬剤師または登録販売者のいる店なら、その場で質問できます。',
  },
  '2.5': {
    label: '指定第2類医薬品',
    cls: 'risk-2-5',
    short: 'ドラッグストアでもネットでも買えます',
    detail:
      'ネット通販でも買えますが、「使ってはいけない人」が決められている薬です。パッケージの「してはいけないこと」を読んでから買ってください。',
  },
  '3': {
    label: '第3類医薬品',
    cls: 'risk-3',
    short: 'ドラッグストアでもネットでも買えます',
    detail: 'ドラッグストアの棚からも、ネット通販でも買えます。',
  },
  '4': {
    label: '指定医薬部外品',
    cls: 'risk-none',
    short: 'ドラッグストアでもネットでも買えます',
    detail:
      '医薬品ではなく「指定医薬部外品」です。薬剤師や登録販売者がいない店でも販売でき、ネット通販でも買えます。',
  },
};

export function riskInfoFor(risk: number): RiskInfo {
  return RISK_INFO[String(risk)] ?? RISK_INFO['2'];
}

const KIDS_RE = /ジュニア|こども|子ども|子供|小児|キッズ/;
/** 貼り薬・塗り薬（外用）らしい製品名。groupBy: 'route' のときだけ使う */
const TOPICAL_RE = /テープ|パップ|ゲル|ローション|クリーム|軟膏|スプレー|プラスター|シップ|湿布|液|貼|塗|外用/;

/** ページ本文・meta・OG画像が共通で使う要約（市販薬一覧・1か月の上乗せ・区分・代表製品名2つ） */
export function switchAnswerSummary(entry: SwitchDrug) {
  const matches = getOtcMatchesForSwitch(entry, 9999);
  const monthly = getSwitchMonthly(entry);
  const risk = riskInfoFor(entry.answer?.otcRisk ?? 2);
  /** 区分の一言。otcRiskNote があればそれを優先 */
  const riskLine = entry.answer?.otcRiskNote ?? risk.short;
  // 代表製品名: 処方薬名で始まる製品（アレグラFX）と、名前で足した製品（アレルビ）を優先して2つ
  const brand = entry.rxName.replace(/[(（].*$/, '');
  const extra = entry.answer?.extraOtcNames ?? [];
  const picks: string[] = [];
  const first = matches.find((m) => m.name.startsWith(brand));
  const second = matches.find((m) => extra.some((n) => m.name.includes(n)));
  if (first) picks.push(first.name);
  if (second && !picks.includes(second.name)) picks.push(second.name);
  for (const m of matches) {
    if (picks.length >= 2) break;
    if (!picks.includes(m.name)) picks.push(m.name);
  }
  return { matches, monthly, risk, riskLine, topNames: picks };
}

function MedicineGrid({ list, badge = '同成分' }: { list: Medicine[]; badge?: string }) {
  return (
    <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
      {list.map((m) => (
        <MedicineCard key={m.id} med={m} badge={badge} />
      ))}
    </div>
  );
}

/** 行の一覧（試し版d）。1つの白い箱の中に、薬を1行ずつ線で区切って並べる。
 *  はじめの first 品だけ見せ、残りは「残り○品を見る」を押すと開く（リンクは HTML に残る） */
function MedicineRows({ list, first = 5, boxed = true }: { list: Medicine[]; first?: number; boxed?: boolean }) {
  const row = (m: Medicine) => {
    const risk = riskLabel(m.risk, m.itype);
    return (
      <li key={m.id} className={`border-t first:border-t-0 ${boxed ? 'border-gray-200' : 'border-gray-400/60'}`}>
        <Link href={`/medicines/${m.slug}/`} className={`flex min-h-[56px] items-center gap-3 py-3 ${boxed ? 'px-4' : ''}`}>
          <span className="min-w-0 flex-1">
            <span className="block text-lg font-bold leading-snug text-gray-900">{m.name}</span>
            <span className="block truncate text-sm text-gray-700">
              {whatFor(m)}
              {m.maker ? `｜${m.maker}` : ''}
            </span>
          </span>
          {risk && <span className={`flex-none ${riskClass(m.risk, m.itype)}`}>{risk}</span>}
          <span className="flex-none text-gray-400" aria-hidden="true">
            ›
          </span>
        </Link>
      </li>
    );
  };
  const head = list.slice(0, first);
  const rest = list.slice(first);
  return (
    <div className={boxed ? 'overflow-hidden rounded-2xl border border-gray-300 bg-white' : 'border-y border-gray-400/60'}>
      <ul>{head.map(row)}</ul>
      {rest.length > 0 && (
        <details className={`border-t ${boxed ? 'border-gray-200' : 'border-gray-400/60'}`}>
          <summary className="flex min-h-[52px] cursor-pointer items-center justify-center px-4 text-base font-bold text-brand-ink underline underline-offset-2">
            残り{rest.length}品を見る
          </summary>
          <ul className={`border-t ${boxed ? 'border-gray-200' : 'border-gray-400/60'}`}>{rest.map(row)}</ul>
        </details>
      )}
    </div>
  );
}

export default async function SwitchAnswerPage({ entry }: { entry: SwitchDrug }) {
  const a = entry.answer;
  if (!a) return null;
  const { matches, monthly, risk, riskLine, topNames } = switchAnswerSummary(entry);
  const variants = getOtcVariantsForSwitch(entry);
  const combos = getOtcCombosForSwitch(entry, 12);
  const comboCount = entry.answer?.otcComboIds?.length ?? 0;
  const siblings = getSwitchSiblings(entry);
  const count = matches.length;
  // Phase1（生成薬で文章が未承認）: 「同じ／違う」の文章は出さず、データだけで組む
  const hasText = a.same.trim().length > 0 || a.differs.trim().length > 0;
  const generated = entry.source === 'generated';
  const rxList = entry.rxItems ?? []; // 生成薬の処方薬一覧（NDB順）
  const partial = a.partialMatchLabel ?? null; // 「同じ組み合わせは無いが一部同じ」ページ
  const exact = count > 0 && !partial;
  const groupBy = a.groupBy ?? 'age';
  const groupA = groupBy === 'age' ? matches.filter((m) => !KIDS_RE.test(m.name)) : groupBy === 'route' ? matches.filter((m) => !TOPICAL_RE.test(m.name)) : matches;
  const groupB = groupBy === 'age' ? matches.filter((m) => KIDS_RE.test(m.name)) : groupBy === 'route' ? matches.filter((m) => TOPICAL_RE.test(m.name)) : [];
  const groupLabels = groupBy === 'route' ? ['飲み薬', '貼り薬・塗り薬'] : ['大人用', '子ども用'];
  const isTarget = entry.otcSimilarNo != null;
  const ing = isTarget && entry.otcSimilarNo != null ? getOtcSimilarByNo(entry.otcSimilarNo) : null;
  const rxItems = isTarget && entry.otcSimilarNo != null ? getItemsByNo(entry.otcSimilarNo) : [];
  const dateLabel = getYakkaDateLabel();
  const path = `/switch/${entry.slug}/`;

  const relatedColumns = await pickRelatedColumns({
    ingredients: [entry.genericName, ...entry.ingredientKeys],
    keywords: [entry.rxName, entry.categoryLabel],
    limit: 3,
  });

  const breadcrumbs = [
    { name: 'ホーム', href: '/' },
    { name: '処方薬から探す', href: '/switch/' },
    { name: entry.rxName },
  ];

  const feeLine = (m: SwitchMonthly) =>
    `${m.qtyLabel}もらう場合、3割負担の方は薬代が約${yen(m.e3.before)}→約${yen(m.e3.after)}（+約${yen(m.e3.diff)}）、2割負担で+約${yen(m.e2.diff)}、1割負担で+約${yen(m.e1.diff)}増える計算です`;

  const faqs = [
    {
      q: `${entry.rxName}と同じ成分の市販薬はありますか？`,
      a: exact
        ? `あります。${entry.rxName}の有効成分（${entry.genericName}）を含む市販薬は${topNames.join('・')}など${count}品です。${a.same}`.trim()
        : partial
          ? `${a.same} ${a.differs}`
          : comboCount > 0
            ? `${entry.genericName}だけでできた市販薬はありませんが、${entry.genericName}にほかの成分が加わった市販薬が${comboCount}品あります。${entry.altNote ?? ''}`.trim()
            : `${a.same} ${entry.altNote ?? ''}`.trim(),
    },
    {
      q: `${entry.rxName}と同じ成分の市販薬はネット通販で買えますか？`,
      a:
        count > 0 && a.otcRisk === 0
          ? `買えません。${risk.label}なので、薬剤師のいる薬局の店頭で対面で購入します。${risk.detail}`
          : count > 0
          ? `${risk.label}なので買えます。${riskLine} ${risk.detail}`
          : '同じ成分の市販薬が販売されていないため、ネットでも店頭でも買えません。',
    },
    {
      q: `${entry.rxName}は2027年3月からの上乗せ料金（OTC類似薬の特別料金）の対象ですか？`,
      a: isTarget
        ? `対象です。処方のときに薬代の4分の1が上乗せされ、${monthly ? `${monthly.item.name}を${feeLine(monthly)}。` : ''}市販薬として買う場合は上乗せはありません。お子さん（18歳になる年度の末まで）、がんや指定難病の治療で使う方、入院中の方、検査・手術に伴って使う場合、医師が長期の使用が必要と判断した場合、妊娠中・授乳中の方が特定の薬を使う場合などは、上乗せ料金がかかりません。`
        : `厚生労働省が公表した対象77成分に含まれていないため、対象外です。対象の成分は今後見直されることがあります。`,
    },
    ...(hasText
      ? [
          {
            q: '処方薬と市販薬で何が違いますか？',
            a: exact ? `${a.same} 違うのは使える範囲です。${a.differs}` : `${a.same} ${a.differs}`,
          },
        ]
      : []),
    {
      q: '購入するときに気をつけることはありますか？',
      a: `${entry.caution} 症状が続く場合や判断に迷う場合は、自己判断せず医師・薬剤師に相談してください。`,
    },
  ];
  const similarCategory = entry.siteCategory ? { id: entry.siteCategory, label: getCategoryLabel(entry.siteCategory) } : null;

  const shareMessage =
    `【${entry.rxName}と同じ成分の市販薬】\n` +
    (exact
      ? `・市販薬は${count}品（${topNames.join('、')} など）\n`
      : partial
        ? `・同じ組み合わせの市販薬はなし。${partial}が${count}品\n`
        : `・同じ成分の市販薬はありません\n`) +
    (count > 0 ? `・${risk.label}：${riskLine}\n` : '') +
    (isTarget
      ? monthly
        ? `・2027年3月から処方の${entry.rxName}は上乗せ料金の対象。${monthly.qtyLabel}で3割負担なら+約${yen(monthly.e3.diff)}`
        : `・2027年3月から処方の${entry.rxName}は上乗せ料金の対象`
      : `・2027年3月からの上乗せ料金は対象外`);
  const shareX =
    exact
      ? `${entry.rxName}と同じ成分の市販薬は${count}品。${risk.label}なので${risk.short.replace('ます', 'る')}。` +
        (monthly ? `3月からの上乗せ料金は${monthly.qtyLabel.replace(/（.*$/, '')}で+約${yen(monthly.e3.diff)}。` : '')
      : `${entry.rxName}と同じ成分の市販薬は、いまのところありません。`;

  return (
    <>
      <JsonLd
        data={buildBreadcrumbJsonLd(breadcrumbs.map((b) => ({ name: b.name, url: b.href || path })))}
      />
      <JsonLd data={buildFaqJsonLd(faqs)} />

      <article className="container-narrow py-6 text-lg leading-relaxed text-brand-ink md:py-10">
        <Breadcrumb items={breadcrumbs} />

        <header className="mb-5">
          <div className="mb-2 flex flex-wrap items-center gap-2">
            <span className="pill-brand">処方薬からの切替</span>
            <span className="pill-muted">{entry.categoryLabel}</span>
          </div>
          <h1 className="mb-2 text-3xl font-bold leading-tight md:text-4xl">{entry.rxName}と同じ成分の市販薬</h1>
          <p className="text-gray-600">有効成分：{entry.genericName}</p>
        </header>

        {/* ── 答え（この1画面で4点に答える） ──
            2026-11-22: 1つの箱に文章で並べていたのを、3枚の札＋「同じ／違う」の2枚に分けた。
            見出しの「まず結論」はやめ、札ごとに 絵・問い・大きな答え・補足1行 の順に置く。 */}
        <section className="mb-8" aria-label="この薬の要点">
          <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
            {/* 1. 同じ成分の市販薬はあるか */}
            <AnswerTile icon="hako" question="同じ成分の市販薬">
              {exact ? (
                <>
                  <AnswerBig>
                    <span className="text-4xl text-brand md:text-5xl">{count}</span> 品あります
                  </AnswerBig>
                  <AnswerNote>{topNames.join('、')} など</AnswerNote>
                  <AnswerLink href="#otc">一覧を見る</AnswerLink>
                </>
              ) : partial ? (
                <>
                  <AnswerBig>同じ組み合わせはありません</AnswerBig>
                  <AnswerNote>
                    {partial}は{count}品あります
                  </AnswerNote>
                  <AnswerLink href="#otc">一覧を見る</AnswerLink>
                </>
              ) : comboCount > 0 ? (
                <>
                  <AnswerBig>単剤はありません</AnswerBig>
                  <AnswerNote>
                    {entry.genericName}にほかの成分が加わった市販薬は{comboCount}品あります
                  </AnswerNote>
                  <AnswerLink href="#combo">一覧を見る</AnswerLink>
                </>
              ) : (
                <AnswerBig>ありません</AnswerBig>
              )}
            </AnswerTile>

            {/* 2. ネットで買えるか */}
            <AnswerTile icon="cart" question="ネットで買える？">
              {count > 0 && a.otcRisk === 0 ? (
                <>
                  <AnswerBig>店頭のみ</AnswerBig>
                  <div className="mt-2">
                    <span className={risk.cls}>{risk.label}</span>
                  </div>
                  <AnswerNote>{riskLine}</AnswerNote>
                </>
              ) : count > 0 ? (
                <>
                  <AnswerBig>買えます</AnswerBig>
                  <div className="mt-2">
                    <span className={risk.cls}>{risk.label}</span>
                  </div>
                  <AnswerNote>{riskLine}</AnswerNote>
                </>
              ) : comboCount > 0 ? (
                <>
                  <AnswerBig>配合剤なら買えます</AnswerBig>
                  <AnswerNote>
                    同じ成分だけの市販薬は無く、ほかの成分が加わった製品になります。区分は製品ごとに違います。
                  </AnswerNote>
                </>
              ) : (
                <>
                  <AnswerBig>買えません</AnswerBig>
                  <AnswerNote>同じ成分の市販薬が販売されていません</AnswerNote>
                </>
              )}
            </AnswerTile>

            {/* 3. 上乗せ料金 */}
            <AnswerTile icon="en" question="2027年3月からの上乗せ料金">
              {isTarget ? (
                monthly ? (
                  <>
                    <AnswerBig>
                      <span className="text-alert">+約{yen(monthly.e3.diff)}</span>
                    </AnswerBig>
                    <AnswerNote>
                      処方の{monthly.item.name}を{monthly.qtyLabel}もらうと（3割負担）
                    </AnswerNote>
                    <AnswerNote>
                      2割負担なら+約{yen(monthly.e2.diff)}、1割負担なら+約{yen(monthly.e1.diff)}
                    </AnswerNote>
                    <AnswerNote>市販薬として買う場合、上乗せはありません。</AnswerNote>
                  </>
                ) : (
                  <>
                    <AnswerBig>対象</AnswerBig>
                    <AnswerNote>市販薬として買う場合、上乗せはありません。</AnswerNote>
                  </>
                )
              ) : (
                <>
                  <AnswerBig>対象外</AnswerBig>
                  <AnswerNote>対象の77成分に入っていません</AnswerNote>
                </>
              )}
            </AnswerTile>
          </div>

          {/* 4. 処方薬との違い（同じところ／違うところ を左右に分け、1文ずつ箇条書きに） */}
          <h2 className="mb-3 mt-8 border-l-4 border-brand pl-3 text-xl font-bold">
            処方薬との違い
          </h2>
          {hasText ? (
            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
              {a.same.trim().length > 0 && (
                <div className="rounded-2xl bg-brand-light p-5">
                  <div className="mb-2 text-lg font-bold text-brand-dark">同じところ</div>
                  <ul className="space-y-2 text-base leading-relaxed">
                    {splitSentences(a.same).map((t) => (
                      <li key={t} className="flex gap-2">
                        <span className="flex-none font-bold text-brand-ink" aria-hidden="true">
                          ＝
                        </span>
                        <span>{t}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {a.differs.trim().length > 0 && (
                <div className="rounded-2xl border border-gray-300 bg-white p-5">
                  <div className="mb-2 text-lg font-bold text-brand-ink">違うところ</div>
                  <ul className="space-y-2 text-base leading-relaxed">
                    {splitSentences(a.differs).map((t) => (
                      <li key={t} className="flex gap-2">
                        <span className="flex-none font-bold text-gray-500" aria-hidden="true">
                          ≠
                        </span>
                        <span>{t}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          ) : (
            <p className="panel text-base leading-relaxed">
              {count > 0 || comboCount > 0
                ? '市販薬は製品ごとに対象年齢・使える症状・1回の量が違います。購入の前にパッケージと添付文書で確認してください。処方薬との詳しい違いは、添付文書を照合したうえで順次追記します。'
                : entry.altNote}
            </p>
          )}

          <p className="mt-3 text-sm text-gray-600">
            市販薬の一覧はPMDA（医薬品医療機器総合機構）の承認情報、上乗せ額は厚生労働省の薬価基準（{dateLabel}時点）から計算。
            {generated && `処方薬の一覧は${GENERATED_SOURCE_LABEL}から作成。`}
            対象は厚生労働省が公表した77成分にもとづきます。
          </p>
        </section>

        {SWITCH_TRIAL ? (
          <SwitchSection kind="share" title={SWITCH_TRIAL === 'b' ? '家族にも送っておきませんか？' : undefined}>
            <ShareCard
              tone={SWITCH_TRIAL === 'e' ? 'slim-bare' : SWITCH_TRIAL === 'd' ? 'slim' : SWITCH_TRIAL === 'c' ? 'dashed' : SWITCH_TRIAL ? 'bare' : 'default'}
              hideHeading={SWITCH_TRIAL === 'b'}
              heading="家族にも送っておきませんか？"
              lead="「病院の薬、市販で買えるの？」と聞かれたときに、この文章をそのまま送れます。"
              message={shareMessage}
              url={`${SITE_URL}${path}`}
              xText={shareX}
              hashtags={['上乗せ料金', 'OTC類似薬']}
            />
          </SwitchSection>
        ) : (
          <ShareCard
            heading="家族にも送っておきませんか？"
            lead="「病院の薬、市販で買えるの？」と聞かれたときに、この文章をそのまま送れます。"
            message={shareMessage}
            url={`${SITE_URL}${path}`}
            xText={shareX}
            hashtags={['上乗せ料金', 'OTC類似薬']}
          />
        )}

        {/* ── 同じ成分の市販薬 一覧 ── */}
        {count > 0 && (
          <SwitchSection kind="otc" id="otc" title={<>{partial ? `${partial}（${count}品）` : `${entry.rxName}と同じ成分の市販薬 ${count}品`}</>}>
            {groupA.length > 0 && groupB.length > 0 ? (
              <>
                <h3 className="mb-3 text-lg font-bold">
                  {groupLabels[0]}（{groupA.length}品）
                </h3>
                <MedicineGrid list={groupA} />
                <h3 className="mb-3 mt-6 text-lg font-bold">
                  {groupLabels[1]}（{groupB.length}品）
                </h3>
                <MedicineGrid list={groupB} />
              </>
            ) : (
              <MedicineGrid list={matches} />
            )}
            {variants.length > 0 && a.variantNote && (
              <div className="callout-warn mt-4">
                <div className="callout-title">一覧に入れていない製品</div>
                <p className="text-base">
                  {a.variantNote}（
                  {variants.map((v, i) => (
                    <span key={v.id}>
                      {i > 0 && '、'}
                      <Link href={`/medicines/${v.slug}/`} className="font-bold text-brand-ink underline">
                        {v.name}
                      </Link>
                    </span>
                  ))}
                  ）
                </p>
              </div>
            )}
            <p className="mt-3 text-sm text-gray-600">
              一覧はPMDAの承認情報にもとづきます。値段は販売店ごとに違うため載せていません。対象年齢・1回の量は製品ごとにパッケージで確認してください。
            </p>
          </SwitchSection>
        )}

        {comboCount > 0 && (
          <SwitchSection kind="combo" id="combo" title={<>{entry.genericName}にほかの成分が加わった市販薬 {comboCount}品</>}>
            <p className="mb-3 text-base text-gray-700">
              {entry.rxName}の成分に、別の成分を組み合わせた製品です。同じ成分が入っていても、ほかの成分の分だけ効能や注意点が変わります。
            </p>
            {SWITCH_TRIAL === 'd' || SWITCH_TRIAL === 'e' ? (
              <MedicineRows list={combos} boxed={SWITCH_TRIAL === 'd'} />
            ) : (
              <MedicineGrid list={combos} badge={SWITCH_TRIAL ? '＋他の成分' : '同成分'} />
            )}
            {comboCount > combos.length && (
              <p className="mt-2 text-sm text-gray-600">処方数量の多い順に{combos.length}品を表示（全{comboCount}品）。</p>
            )}
          </SwitchSection>
        )}

        {count === 0 && comboCount === 0 && (
          <SwitchSection kind="info" title={<>同じ成分の市販薬は確認できません</>}>
            <div className="callout-warn">
              <p className="text-base">{entry.altNote ?? a.same}</p>
            </div>
            {similarCategory && (
              <p className="mt-3">
                <Link href={`/categories/${similarCategory.id}/`} className="font-bold text-brand-ink underline">
                  似た用途の市販薬（{similarCategory.label}）を成分で探す →
                </Link>
                <span className="ml-1 text-sm text-gray-600">成分は違うので、処方薬の代わりになるとは限りません。</span>
              </p>
            )}
          </SwitchSection>
        )}

        {/* ── 処方薬の一覧（生成薬で、上乗せ対象でない薬）── */}
        {generated && entry.otcSimilarNo == null && rxList.length > 0 && (
          <SwitchSection kind="money" id="rx" title={<>{entry.rxName}の処方薬一覧（先発・ジェネリック・薬価）</>}>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[520px] text-left text-base">
                <thead className="bg-gray-100">
                  <tr>
                    <th className="px-3 py-2 font-bold">処方薬</th>
                    <th className="px-3 py-2 font-bold">区分</th>
                    <th className="px-3 py-2 font-bold">薬価</th>
                  </tr>
                </thead>
                <tbody>
                  {rxList.slice(0, 10).map((it) => (
                    <tr key={`${it.code}-${it.name}`} className="border-t border-gray-200">
                      <td className="px-3 py-2">
                        {it.name}
                        <span className="ml-2 text-sm text-gray-600">{it.maker}</span>
                      </td>
                      <td className="whitespace-nowrap px-3 py-2 text-sm">{it.kind === '後発' ? 'ジェネリック' : it.kind}</td>
                      <td className="whitespace-nowrap px-3 py-2">
                        {yen(it.price)}
                        <span className="text-sm text-gray-600">／{it.spec}</span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="mt-2 text-sm text-gray-600">
              処方数量の多い順に{Math.min(10, rxList.length)}品目（全{rxList.length}品目）。薬価は{dateLabel}時点の薬価基準。
              {entry.rxName}は2027年3月からの上乗せ料金の対象に入っていないため、薬代に上乗せはありません。
            </p>
          </SwitchSection>
        )}

        {/* ── ネットで買える区分 ── */}
        {count > 0 && (
        <SwitchSection kind="info" id="online" title={<>ネットで買えるか（{risk.label}）</>}>
          <div className="panel">
            <p>
              <span className={`${risk.cls} mr-2 align-middle`}>{risk.label}</span>
              <span className="font-bold">{riskLine}</span>
            </p>
            <p className="mt-2 text-base text-gray-700">{risk.detail}</p>
            <p className="mt-2 text-base text-gray-700">
              市販薬には「要指導医薬品」「第1類」「指定第2類」「第2類」「第3類」の区分があり、要指導医薬品だけはネットで買えません（薬剤師と対面が必要）。
              {a.otcRisk === 0
                ? `${entry.rxName}と同じ成分の市販薬は${risk.label}なので、ネットでは買えません。`
                : `${entry.rxName}と同じ成分の市販薬は${risk.label}なので、この制限はありません。`}
            </p>
          </div>
        </SwitchSection>
        )}

        {/* ── 上乗せ料金 ── */}
        <SwitchSection kind="money" id="fee" title={<>2027年3月からの上乗せ料金</>}>
          {isTarget && entry.otcSimilarNo != null ? (
            <>
              <p>
                処方薬の{entry.rxName}は、{OTC_SIMILAR_META.effectiveLabel}から始まる「OTC類似薬の特別の料金」の対象です
                {ing ? `（対象成分：${ing.name}）` : ''}。通常の1〜3割負担とは別に、薬代の4分の1を上乗せで払います。
              </p>
              {monthly && (
                <div className="panel mt-4">
                  <p className="text-base font-bold text-gray-600">1か月分の目安</p>
                  <p className="mt-1">
                    {monthly.item.name}（薬価{yen(monthly.item.price)}／{monthly.item.spec}）を{monthly.qtyLabel}もらった場合
                  </p>
                  <ul className="mt-2 space-y-1 text-base">
                    <li>
                      上乗せ額：<span className="font-bold text-alert">+{yen(monthly.e3.surcharge)}</span>（薬代{yen(monthly.e3.drugCost)}の4分の1）
                    </li>
                    <li>
                      3割負担の方：約{yen(monthly.e3.before)} → 約{yen(monthly.e3.after)}（<span className="font-bold text-alert">+約{yen(monthly.e3.diff)}</span>）
                    </li>
                    <li>
                      2割負担の方：約{yen(monthly.e2.before)} → 約{yen(monthly.e2.after)}（<span className="font-bold text-alert">+約{yen(monthly.e2.diff)}</span>）
                    </li>
                    <li>
                      1割負担の方：約{yen(monthly.e1.before)} → 約{yen(monthly.e1.after)}（<span className="font-bold text-alert">+約{yen(monthly.e1.diff)}</span>）
                    </li>
                  </ul>
                  <p className="mt-2 text-sm text-gray-600">
                    金額は薬代の部分だけで、診察料・調剤料は含みません。上乗せ分には定率負担がかからないため、負担割合が低い方ほど増える額が大きくなります。
                  </p>
                  <Link
                    href={`${OTC_SIMILAR_PATHS.simulator}?item=${monthly.item.code}`}
                    className="mt-3 inline-block min-h-[48px] rounded-lg border-2 border-brand bg-white px-4 py-2 text-base font-bold text-brand"
                  >
                    自分の量・負担割合で計算する
                  </Link>
                </div>
              )}
              <OtcSimilarPriceTable no={entry.otcSimilarNo} limit={3} />
              {rxItems.length > 0 && (
                <p className="mt-3">
                  <Link href={OTC_SIMILAR_PATHS.ingredient(entry.otcSimilarNo)} className="font-bold text-brand-ink underline">
                    {entry.genericName}の処方薬{rxItems.length}品目すべての薬価と上乗せ額を見る
                  </Link>
                </p>
              )}
            </>
          ) : (
            <div className="panel">
              <p>
                <span className="mr-2 inline-block rounded-md border-2 border-gray-500 px-2.5 py-0.5 text-base font-bold text-gray-800">対象外</span>
                {entry.rxName}は、{OTC_SIMILAR_META.effectiveLabel}からの上乗せ料金の対象（77成分）に入っていません。
              </p>
              <p className="mt-2 text-base text-gray-700">令和9年度以降に対象の拡大が検討されているため、今後変わる可能性があります。</p>
              <Link href={OTC_SIMILAR_PATHS.hub} className="mt-2 inline-block font-bold text-brand-ink underline">
                上乗せ料金の説明と対象成分を見る
              </Link>
            </div>
          )}
        </SwitchSection>

        {/* ── 処方薬との違い・注意 ── */}
        <SwitchSection kind="info" id="diff" title={hasText ? '処方薬と市販薬の違い・切り替えるときの注意' : '切り替えるときの注意'}>
          {hasText && (
            <div className="panel">
              <p>
                <span className="font-bold">同じところ：</span>
                {a.same}
              </p>
              <p className="mt-3">
                <span className="font-bold">違うところ：</span>
                {a.differs}
              </p>
              {a.sources && a.sources.length > 0 && (
                <p className="mt-3 text-sm text-gray-600">
                  出典：
                  {a.sources.map((u, i) => (
                    <span key={u}>
                      {i > 0 && '、'}
                      <a href={u} target="_blank" rel="noopener noreferrer" className="underline">
                        {u.replace(/^https?:\/\//, '').slice(0, 40)}
                      </a>
                    </span>
                  ))}
                </p>
              )}
            </div>
          )}
          <div className="callout-warn mt-4">
            <div className="callout-title">注意</div>
            <p className="text-base leading-relaxed">{entry.caution}</p>
          </div>
        </SwitchSection>

        {/* ── よくある質問（JSON-LD と同じ内容を本文にも出す） ── */}
        <SwitchSection kind="info" id="faq" title={<>よくある質問</>}>
          <dl className="space-y-4">
            {faqs.map((f) => (
              <div key={f.q} className="panel">
                <dt className="font-bold">Q. {f.q}</dt>
                <dd className="mt-2 text-base text-gray-800">{f.a}</dd>
              </div>
            ))}
          </dl>
        </SwitchSection>

        {/* ── 同じ用途のほかの処方薬 ── */}
        {siblings.length > 0 && (
          <SwitchSection kind="info" title={<>同じ用途のほかの処方薬</>}>
            <ul className="grid grid-cols-1 gap-2 md:grid-cols-2">
              {siblings.map((s) => (
                <li key={s.slug}>
                  <Link
                    href={`/switch/${s.slug}/`}
                    className="flex min-h-[52px] items-center justify-between rounded-lg border border-gray-200 bg-white px-4 py-2 font-bold text-brand-ink"
                  >
                    <span>{s.rxName}と同じ成分の市販薬</span>
                    <span aria-hidden="true">→</span>
                  </Link>
                </li>
              ))}
            </ul>
          </SwitchSection>
        )}

        {/* ── 関連コラム ── */}
        {relatedColumns.length > 0 && (
          <SwitchSection kind="info" title={<>関連コラム</>}>
            <ul className="grid grid-cols-1 gap-3 md:grid-cols-3">
              {relatedColumns.map((c) => (
                <li key={c.id} className="card p-4">
                  <Link href={columnHref(c)} className="block">
                    {c.tag && <span className="pill-brand mb-1">{c.tag}</span>}
                    <span className="block text-base font-bold leading-snug text-brand-ink">{c.title}</span>
                    {c.summary && (
                      <span className="mt-1 block text-sm leading-relaxed text-gray-600">
                        {c.summary.length > 70 ? `${c.summary.slice(0, 70)}…` : c.summary}
                      </span>
                    )}
                  </Link>
                </li>
              ))}
            </ul>
          </SwitchSection>
        )}

        {/* ── 制度の背景（1行） ── */}
        <section className="mb-8 rounded-xl bg-gray-50 p-4 text-base">
          <p>
            市販薬と同じ成分の処方薬（OTC類似薬）に薬代の4分の1を上乗せする制度は、{OTC_SIMILAR_META.lawLabel}で決まり、
            対象は厚生労働省の公表で{OTC_SIMILAR_META.ingredientCount}成分・{OTC_SIMILAR_META.itemCountLabel}です。
          </p>
          <p className="mt-2">
            <Link href={OTC_SIMILAR_PATHS.hub} className="font-bold text-brand-ink underline">
              なぜ上乗せ？いくら増える？かからない人は？
            </Link>
          </p>
        </section>

        <aside className="mt-10 rounded bg-gray-50 p-4 text-sm leading-relaxed text-gray-600">
          <p>
            当ページは処方薬から市販薬への切替を保証・推奨するものではなく、PMDA・厚生労働省の公開情報を整理した参考情報です。同じ成分でも効果・安全性が同一であることを意味しません。購入・使用の前に必ず薬剤師または登録販売者に相談し、症状が続く場合・悪化する場合は医療機関を受診してください。
          </p>
        </aside>

        <div className="mt-6 flex flex-wrap gap-x-6 gap-y-2 text-base">
          <Link href="/switch/" className="text-brand underline">
            ← 他の処方薬から探す
          </Link>
          <Link href={OTC_SIMILAR_PATHS.name} className="text-brand underline">
            薬の名前で上乗せ対象か調べる →
          </Link>
        </div>
      </article>
    </>
  );
}
