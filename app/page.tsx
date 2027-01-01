import type { Metadata } from 'next';
import Link from 'next/link';
import { Icon } from '@/components/icons/Icon';
import { HomeSearch } from '@/components/home/HomeSearch';
import { getAllMedicines, getAllSymptoms, getMedicineBySlug } from '@/lib/medicines';
import { resolveSymptomCategories } from '@/lib/symptom-categories';
import { OTC_SIMILAR_META } from '@/lib/otc-similar-77';
import featuredRaw from '@/data/agent/featured.json';
import { isIndexableMedicine } from '@/lib/indexable';
import { buildMetadata, buildWebsiteJsonLd } from '@/lib/seo';
import { JsonLd } from '@/components/layout/JsonLd';
import { HeroArt, SymptomArt } from '@/components/home/HomeArt';
import { TRIAL } from '@/lib/design-trial';

// 配置先: app/page.tsx（トップページ）
// 2026-12-30 UI・UX改善の試し版: 「薬の名前で検索」をいちばん上に置き、次に症状の分類（絵つき）。
//   並び順: キャッチコピー → 検索窓 → 症状から探す → 処方薬から／質問に答えて → 上乗せ料金の特集
//           → よく調べられている薬 → お役立ち情報 → サイトについて（出典）
//   色は深緑1色と白・淡い緑・グレー。赤は警告と重要なお知らせだけ（上乗せ料金の特集には使わない）。
//   以前あった入口（条件で探す・成分辞典・薬の一覧・50音順・77成分・被害報告・今日の薬）はすべて残している。

// 2027-01-01 他社サイトの調査をもとにした試し版（lib/design-trial.ts で切り替え）:
//   bands   … 区切りごとに白と薄い緑の地を交互に敷く
//   art     … 最初の画面にイラスト、症状の分類に色つきの丸
//   compact … 「今日の薬」をたたんでトップを短くする（リンクはHTMLに残るので検索エンジンからは見える）

/** 区切り1つ分。bands のときは横いっぱいの地を敷く。そうでないときは今までどおりの間隔 */
function Band({ tint = false, first = false, last = false, children }: { tint?: boolean; first?: boolean; last?: boolean; children: React.ReactNode }) {
  const inner = 'mx-auto max-w-5xl px-5 text-lg leading-relaxed text-brand-ink md:px-6';
  if (TRIAL.bands) {
    return (
      <div className={`${tint ? 'bg-brand-light' : 'bg-white'} py-8 md:py-10`}>
        <div className={inner}>{children}</div>
      </div>
    );
  }
  return (
    <div className={`${inner} ${first ? 'pt-8 md:pt-10' : 'pt-10'} ${last ? 'pb-10 md:pb-14' : ''}`}>{children}</div>
  );
}

// 1日1回作り直す（「今日の薬」のリンクを日替わりにするため）
export const revalidate = 86400;

/** 日付から決まる12品。検索エンジンがトップから毎日違う薬ページを見つけられるようにする */
function pickTodaysMedicines(count = 12) {
  const pool = getAllMedicines().filter((m) => isIndexableMedicine(m));
  if (pool.length === 0) return [];
  const day = Math.floor(Date.now() / 86400000);
  const start = (day * 7919) % pool.length; // 7919は素数。日ごとに離れた位置から取る
  return Array.from({ length: Math.min(count, pool.length) }, (_, i) => pool[(start + i * 613) % pool.length]);
}

/**
 * よく調べられている薬（成長エージェントが毎週土曜に選ぶ）。
 * 検索で8〜20位にいる薬ページをトップから直接リンクして、評価を押し上げる。
 * 存在しない・noindex の薬は出さない。
 */
function pickFeaturedMedicines(max = 12) {
  const slugs = ((featuredRaw as { medicines?: unknown }).medicines ?? []) as unknown[];
  const out: ReturnType<typeof getAllMedicines> = [];
  for (const s of slugs) {
    if (typeof s !== 'string') continue;
    const m = getMedicineBySlug(s);
    if (m && isIndexableMedicine(m)) out.push(m);
    if (out.length >= max) break;
  }
  return out;
}

export const metadata: Metadata = buildMetadata({
  title: '市販薬を成分・リスク区分で比較|クスリノコンパス',
  description:
    '市販薬(OTC医薬品)1万品以上をPMDA公開情報から成分・症状・リスク区分で比較。2027年3月からの「上乗せ料金」の対象かどうかも、お薬手帳を撮るだけで調べられます。広告・案件なしの中立情報サイト。',
  path: '/',
});

function EntryCard({ href, title, note, icon }: { href: string; title: string; note: string; icon?: string }) {
  return (
    <Link
      href={href}
      className="flex min-h-[76px] items-center gap-4 rounded-2xl border border-gray-200 bg-white px-5 py-4 shadow-sm transition hover:border-brand hover:shadow-md"
    >
      {icon && (
        <span className="flex flex-none rounded-xl bg-brand-light p-2 text-brand">
          <Icon name={icon} size={32} />
        </span>
      )}
      <span className="block flex-1">
        <span className="block text-lg font-bold text-brand-ink md:text-xl">{title}</span>
        <span className="mt-1 block text-base text-gray-700">{note}</span>
      </span>
      <span className="shrink-0 text-2xl text-brand" aria-hidden="true">
        ›
      </span>
    </Link>
  );
}

function MedicineLinks({ list }: { list: ReturnType<typeof getAllMedicines> }) {
  return (
    <ul className="mt-4 grid grid-cols-1 gap-x-6 sm:grid-cols-2 md:grid-cols-3">
      {list.map((m) => (
        <li key={m.id} className="border-b border-gray-200">
          <Link href={`/medicines/${m.slug}/`} className="flex min-h-[52px] items-center justify-between gap-3 py-2 hover:text-brand">
            <span className="min-w-0">
              <span className="block text-base text-brand-ink md:text-lg">{m.name}</span>
              <span className="block text-sm text-gray-600">{(m.maker || '').replace(/^[／/]\s*/, '').replace(/\s*HTML$/, '')}</span>
            </span>
            <span className="shrink-0 text-gray-400" aria-hidden="true">
              ›
            </span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

const MORE_LINKS: { href: string; title: string; note: string }[] = [
  { href: '/columns/', title: 'コラム', note: '市販薬の選び方、安全な使い方、上乗せ料金の解説' },
  { href: '/ingredients/', title: '成分を調べる（成分辞典）', note: '成分の名前から、はたらきと、それを含む市販薬を見る' },
  { href: '/sagasu/', title: '条件で探す', note: '眠くならない・カフェインなし・子ども用など' },
  { href: '/medicines/', title: '薬の一覧', note: '分類・リスク区分・眠気の有無で絞り込む' },
  { href: '/medicines/index/', title: '薬の一覧（50音順）', note: '商品名の頭文字から' },
  { href: '/damage-reports/', title: '被害報告を見る・報告する', note: '市販薬や健康食品で困ったことがあれば' },
];

export default function HomePage() {
  const total = getAllMedicines().length;
  const featured = pickFeaturedMedicines();
  const featuredIds = new Set(featured.map((m) => m.id));
  const todays = pickTodaysMedicines().filter((m) => !featuredIds.has(m.id));
  const categories = resolveSymptomCategories(getAllSymptoms());

  return (
    <>
      <JsonLd data={buildWebsiteJsonLd()} />

      {/* 1〜3. キャッチコピーと検索窓（最初の画面に収める） */}
      <div className="bg-gradient-to-b from-[#dcebfa] to-brand-light">
        <div className="mx-auto max-w-5xl px-5 pb-6 pt-6 md:px-6 md:pb-10 md:pt-8">
          <div className={TRIAL.art ? 'md:flex md:items-center md:gap-6' : undefined}>
            <div className="min-w-0 flex-1">
              <h1 className="text-[26px] font-bold leading-snug text-brand-ink md:text-4xl">
                知りたい薬が、
                <br className="sm:hidden" />
                すぐに見つかる。
              </h1>
              <p className="mt-2 text-base text-gray-700 md:text-lg">
                市販薬を、成分・症状・リスク区分で比べられる情報サイトです。
              </p>
            </div>
            {TRIAL.art ? <HeroArt className="hidden h-[190px] w-auto flex-none md:block lg:h-[210px]" /> : null}
          </div>
          <div className="mt-4 md:mt-6">
            <HomeSearch />
          </div>
          <ul className="mt-4 flex flex-wrap gap-2 text-sm text-gray-700 md:text-base">
            {[
              <><span className="font-bold text-brand-ink">{total.toLocaleString('ja-JP')}品</span>を掲載</>,
              <>出典は<span className="font-bold text-brand-ink">PMDA・厚生労働省</span></>,
              <><span className="font-bold text-brand-ink">広告なし</span></>,
            ].map((t, i) => (
              <li key={i} className="inline-flex items-center gap-1.5 rounded-full bg-white/80 px-3 py-1.5">
                <svg viewBox="0 0 20 20" width="16" height="16" aria-hidden="true" className="flex-none text-brand">
                  <path d="M4 10.5l4 4 8-9" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
                <span>{t}</span>
              </li>
            ))}
          </ul>
        </div>
      </div>

      {/* 4. 症状から探す（絵つきの10分類） */}
      <Band first>
        <section aria-labelledby="home-symptoms">
          <h2 id="home-symptoms" className="border-l-[6px] border-brand pl-3 text-[22px] font-bold leading-tight md:text-2xl">
            症状から探す
          </h2>
          <ul className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-3 md:grid-cols-5">
            {categories.map((c, i) => (
              <li key={c.id}>
                <Link
                  href={c.href}
                  className={`flex h-full flex-col items-center justify-center gap-2 rounded-2xl border border-gray-200 bg-white px-2 py-3 text-center shadow-sm transition hover:border-brand hover:shadow-md ${TRIAL.art ? 'min-h-[124px]' : 'min-h-[104px]'}`}
                >
                  {TRIAL.art ? <SymptomArt icon={c.icon} index={i} /> : <Icon name={c.icon} size={44} className="text-brand" />}
                  <span className="text-base font-bold leading-tight text-brand-ink md:text-lg">{c.label}</span>
                </Link>
              </li>
            ))}
          </ul>
          <p className="mt-4">
            <Link href="/symptoms/" className="btn-outline min-h-[52px] w-full bg-white px-6 text-lg sm:w-auto">
              すべての症状を見る ›
            </Link>
          </p>
        </section>
      </Band>

      {/* 5・6. 処方薬から探す／質問に答えて探す ＋ 7. 上乗せ料金の特集（赤は使わない。検索より目立たせない） */}
      <Band tint>
        <section aria-labelledby="home-other-ways">
          <h2 id="home-other-ways" className="border-l-[6px] border-brand pl-3 text-[22px] font-bold leading-tight md:text-2xl">
            ほかの探し方
          </h2>
          <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2">
            <EntryCard icon="capsule" href="/switch/" title="処方薬から探す" note="ロキソニン、アレグラ、ヒルドイドなど、病院の薬の名前から同じ成分の市販薬を" />
            <EntryCard icon="shitsumon" href="/akinator/" title="質問に答えて薬を探す" note="いくつかの質問に答えると、候補を絞り込みます" />
          </div>
        </section>

        <section className="mt-8 rounded-2xl border border-gray-200 bg-white p-5 shadow-sm md:p-7" aria-labelledby="home-feature">
          <p className="flex flex-wrap items-center gap-2 text-sm font-bold text-gray-700 md:text-base">
            <span className="rounded-full bg-brand px-3 py-0.5 text-white">特集</span>
            <span>{OTC_SIMILAR_META.effectiveLabel}から</span>
          </p>
          <h2 id="home-feature" className="mt-2 text-xl font-bold leading-snug md:text-2xl">
            病院の薬の「上乗せ料金」を調べる
          </h2>
          <p className="mt-2 text-base text-gray-700">
            市販薬と同じ成分の処方薬（{OTC_SIMILAR_META.ingredientCount}成分）は、薬代の4分の1を別に払うようになります。お薬手帳を撮るだけで、対象の薬といくら増えるかがわかります。
          </p>
          <div className="mt-4 flex flex-col gap-3 sm:flex-row">
            <Link href="/otc-similar/" className="btn-primary min-h-[52px] px-6 text-lg">
              上乗せ料金を調べる
            </Link>
            <Link href="/otc-similar/all/" className="btn-outline min-h-[52px] px-6 text-lg">
              対象の{OTC_SIMILAR_META.ingredientCount}成分を見る
            </Link>
          </div>
        </section>
      </Band>

      <Band>
        {/* 8. よく調べられている薬（成長エージェントが毎週選ぶ） */}
        {featured.length > 0 ? (
          <section aria-labelledby="home-featured">
            <h2 id="home-featured" className="border-l-[6px] border-brand pl-3 text-[22px] font-bold leading-tight md:text-2xl">
              よく調べられている薬
            </h2>
            <p className="mt-2 text-base text-gray-700">最近、検索で調べられることが多い薬です。</p>
            <MedicineLinks list={featured} />
          </section>
        ) : null}

        {/* 今日の薬（日替わり。検索エンジンがトップから毎日違う薬ページを見つけられるように残す） */}
        {todays.length > 0 ? (
          TRIAL.compact ? (
            <details className={`${featured.length > 0 ? 'mt-8' : ''} rounded-2xl border border-gray-200 bg-white px-5 py-3 shadow-sm`}>
              <summary className="flex min-h-[52px] cursor-pointer items-center text-lg font-bold text-brand-ink">
                今日の薬（{todays.length}品）を見る
              </summary>
              <p className="mt-1 text-base text-gray-700">毎日入れ替わります。見かけたことのある薬があれば、成分を見てみてください。</p>
              <MedicineLinks list={todays} />
            </details>
          ) : (
            <section className={featured.length > 0 ? 'mt-10' : ''} aria-labelledby="home-todays">
              <h2 id="home-todays" className="border-l-[6px] border-brand pl-3 text-[22px] font-bold leading-tight md:text-2xl">
                今日の薬
              </h2>
              <p className="mt-2 text-base text-gray-700">毎日入れ替わります。見かけたことのある薬があれば、成分を見てみてください。</p>
              <MedicineLinks list={todays} />
            </section>
          )
        ) : null}
      </Band>

      <Band tint last>
        {/* 9. お役立ち情報（カードを並べず、線で区切った一覧にする） */}
        <section aria-labelledby="home-more">
          <h2 id="home-more" className="border-l-[6px] border-brand pl-3 text-[22px] font-bold leading-tight md:text-2xl">
            お役立ち情報
          </h2>
          <ul className="mt-4 grid grid-cols-1 gap-x-6 md:grid-cols-2">
            {MORE_LINKS.map((l) => (
              <li key={l.href} className={TRIAL.bands ? 'border-b border-brand/20' : 'border-b border-gray-200'}>
                <Link href={l.href} className="flex min-h-[64px] items-center justify-between gap-3 py-3 hover:text-brand">
                  <span className="block">
                    <span className="block text-lg font-bold text-brand-ink">{l.title}</span>
                    <span className="block text-base text-gray-700">{l.note}</span>
                  </span>
                  <span className="shrink-0 text-xl text-brand" aria-hidden="true">
                    ›
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        </section>

        {/* 10. サイトについて・出典 */}
        <section className={`mt-10 rounded-2xl p-5 text-base text-gray-700 ${TRIAL.bands ? 'bg-white' : 'bg-gray-100'}`} aria-labelledby="home-about">
          <h2 id="home-about" className="text-lg font-bold text-brand-ink">
            このサイトについて
          </h2>
          <p className="mt-2">
            当サイトは個人が運営する無料の情報サイトです。広告や企業からの依頼で製品をすすめることはありません。
            情報はPMDA（医薬品医療機器総合機構）と厚生労働省の公開資料をもとに整理しています。
            薬を使う前には添付文書（箱に入っている説明書）を確認し、薬剤師や登録販売者に相談してください。
          </p>
          <p className="mt-3">
            <Link href="/about/" className="underline underline-offset-4">当サイトについて</Link>
            <span className="mx-2">／</span>
            <Link href="/contact/" className="underline underline-offset-4">お問い合わせ</Link>
          </p>
        </section>
      </Band>
    </>
  );
}
