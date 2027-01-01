'use client';

import Link from 'next/link';
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { trackEvent } from '@/lib/analytics';

type IndexItem = {
  n: string; // name
  s: string; // slug
  m: string; // maker
  sl: string; // seller(発売元)
  c: string; // category id
  r: number; // risk (1/2/2.5/3/0=不明/-1=機能性/-2=医薬部外品)
  d: number; // drowsy 0/1
  g: string[]; // symptom tags
  i: string[]; // ingredients(先頭3つまで)
  ic?: number; // 成分の総数
};

type CategoryOption = { id: string; label: string; count: number };

const RISK_FILTERS: { value: number; label: string }[] = [
  { value: 1, label: '第1類' },
  { value: 2.5, label: '指定第2類' },
  { value: 2, label: '第2類' },
  { value: 3, label: '第3類' },
  { value: -3, label: '指定医薬部外品' },
  { value: -2, label: '医薬部外品' },
  { value: -1, label: '機能性表示' },
];

type SortKey = 'rec' | 'name' | 'risk-asc' | 'risk-desc';

/** リスクの強さ(並び替え用): 第1類が最も高い */
function riskSeverity(r: number): number {
  if (r === 1) return 5;
  if (r === 2.5) return 4;
  if (r === 2) return 3;
  if (r === 3) return 2;
  if (r === -3) return 1.5;
  if (r === -2) return 1;
  if (r === -1) return 0.5;
  return 0;
}

function riskLabel(r: number): string {
  if (r === -1) return '機能性';
  if (r === -2) return '医薬部外品';
  if (r === -3) return '指定医薬部外品';
  if (r === 1) return '第1類';
  if (r === 2) return '第2類';
  if (r === 2.5) return '指定第2類';
  if (r === 3) return '第3類';
  return '区分未確認';
}

function riskBadgeClass(r: number): string {
  if (r === -1) return 'risk-functional';
  if (r === -2) return 'risk-quasi';
  if (r === -3) return 'risk-dquasi';
  if (r === 1) return 'risk-1';
  if (r === 2) return 'risk-2';
  if (r === 2.5) return 'risk-2-5';
  if (r === 3) return 'risk-3';
  return 'risk-none';
}

/** メーカー名の前後に付いた取り込み時のごみ（先頭の「／」、末尾の「HTML」）を表示のときだけ落とす */
function cleanMaker(m: string): string {
  return (m || '').replace(/^[／/]\s*/, '').replace(/\s*HTML$/, '').trim();
}

/** ひらがな→カタカナ・全角英数→半角・小文字化して比較用に正規化 */
function normalize(s: string): string {
  return s
    .replace(/[ぁ-ん]/g, (ch) => String.fromCharCode(ch.charCodeAt(0) + 0x60))
    .replace(/[Ａ-Ｚａ-ｚ０-９]/g, (ch) =>
      String.fromCharCode(ch.charCodeAt(0) - 0xfee0)
    )
    .toLowerCase()
    .trim();
}

const PAGE_SIZE = 24;

/** 絞り込みパネルで使う共通のセレクト */
const SELECT_CLASS =
  'w-full min-h-[52px] rounded-xl border border-gray-400 bg-white px-3 py-2 ' +
  'text-lg text-brand-ink focus:border-brand focus:outline-none focus:ring-2 focus:ring-brand/30';

/** しぼり込みの見出し(小さい灰色をやめ、本文と同じ大きさで) */
const LABEL_CLASS = 'mb-2 block text-base font-bold text-brand-ink';

/** 選ぶ／外すのボタン(区分・眠気)。44px以上、選択中は濃い緑＋チェック */
function toggleClass(on: boolean): string {
  return (
    'inline-flex min-h-[48px] items-center gap-1 rounded-xl border px-3 py-2 text-base font-bold transition ' +
    (on
      ? 'border-brand-dark bg-brand-dark text-white'
      : 'border-gray-400 bg-white text-brand-ink hover:border-brand hover:bg-brand-light')
  );
}

function Check() {
  return (
    <svg aria-hidden="true" className="h-5 w-5 flex-none" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round">
      <path d="m5 12.5 4.5 4.5L19 7.5" />
    </svg>
  );
}

function Cross({ className = 'h-4 w-4' }: { className?: string }) {
  return (
    <svg aria-hidden="true" className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round">
      <path d="M18 6 6 18M6 6l12 12" />
    </svg>
  );
}

/**
 * 一覧ページの絞り込みブラウザ。
 *
 * 【一覧ページ(/medicines/)での使い方】
 *   絞り込みなし → children(カテゴリ別のサーバーレンダリング一覧)を表示。
 *   絞り込みあり → childrenを隠し、検索結果をページ本体として全幅表示。
 *
 * 【成分ページなどでの使い方】
 *   restrictTo に対象の slug 配列を渡すと、その範囲内だけを検索対象にする。
 *   showResultsWithoutQuery を付けると、条件未入力でも結果一覧を表示する。
 *
 * 【スクロール時の挙動】
 *   絞り込みパネル自体は追従させない(展開すると縦700px級になり、結果一覧を覆うため)。
 *   代わりに、パネルを通り過ぎたら高さ約56pxの「条件バー」を固定表示する。
 *   条件はチップで表示し、✕ で個別に外せる。全面的に変えたいときは
 *   「条件を変更」でパネルまでスクロールして戻る。
 *
 * 【2026-12-30 UI・UX改善（指示書⑦）】
 *   ・しぼり込みは全部はじめから見せる(「詳しく絞り込む」の折りたたみをやめた)。字とボタンを大きく。
 *   ・結果の上に「件数」と「しぼり込み中の条件(✕で外せる)」を常に出す。
 *   ・結果のカードは 商品名／区分／使いみち／主な成分／メーカー を同じ位置に並べる。
 *     色は区分のバッジだけ(左の色帯・紫の「眠気あり」・#タグをやめた)。
 *   ・並び順の「おすすめ順」は「標準」に(特定の薬をすすめているように読めるため)。
 */
export function MedicineBrowser({
  categories,
  children,
  restrictTo,
  placeholder = '薬の名前・成分名',
  showResultsWithoutQuery = false,
}: {
  categories: CategoryOption[];
  children: ReactNode;
  /** 指定したslugの薬だけを検索対象にする(成分ページなどで使用) */
  restrictTo?: string[];
  /** 検索窓のプレースホルダ */
  placeholder?: string;
  /** 条件未入力でも結果一覧を表示する */
  showResultsWithoutQuery?: boolean;
}) {
  const [items, setItems] = useState<IndexItem[] | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [q, setQ] = useState('');
  const [cat, setCat] = useState('');
  const [risks, setRisks] = useState<number[]>([]);
  const [noDrowsy, setNoDrowsy] = useState(false);
  const [symptom, setSymptom] = useState('');
  const [sort, setSort] = useState<SortKey>('rec');
  const [visible, setVisible] = useState(PAGE_SIZE);
  const [barVisible, setBarVisible] = useState(false);
  const trackTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const panelRef = useRef<HTMLElement>(null);
  const sentinelRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let alive = true;
    fetch('/api/medicine-index/')
      .then((r) => {
        if (!r.ok) throw new Error(String(r.status));
        return r.json();
      })
      .then((data: { items: IndexItem[] }) => {
        if (alive) setItems(data.items || []);
      })
      .catch(() => {
        if (alive) setLoadError(true);
      });
    return () => {
      alive = false;
    };
  }, []);

  // パネル直下のセンチネルが画面上端(ヘッダー分)より上に出たら条件バーを出す
  useEffect(() => {
    const el = sentinelRef.current;
    if (!el || typeof IntersectionObserver === 'undefined') return;
    const io = new IntersectionObserver(
      ([entry]) => setBarVisible(!entry.isIntersecting),
      { rootMargin: '-72px 0px 0px 0px', threshold: 0 }
    );
    io.observe(el);
    return () => io.disconnect();
  }, []);

  // 検索実行の計測(800msデバウンス)
  useEffect(() => {
    if (!q.trim()) return;
    if (trackTimer.current) clearTimeout(trackTimer.current);
    trackTimer.current = setTimeout(() => {
      trackEvent('explorer_search', { q: q.trim() });
    }, 800);
    return () => {
      if (trackTimer.current) clearTimeout(trackTimer.current);
    };
  }, [q]);

  // 検索対象を限定する場合のslug集合
  const restrictSet = useMemo(
    () => (restrictTo ? new Set(restrictTo) : null),
    [restrictTo]
  );

  // ユーザーが何らかの条件を入力しているか
  const hasCondition =
    q.trim().length > 0 ||
    cat !== '' ||
    risks.length > 0 ||
    noDrowsy ||
    symptom !== '';

  // 結果一覧を表示するか
  const isFiltering = showResultsWithoutQuery || hasCondition;

  // 症状タグの候補(データから頻度順に集計)
  const symptomOptions = useMemo(() => {
    if (!items) return [];
    const count = new Map<string, number>();
    for (const it of items) {
      if (restrictSet && !restrictSet.has(it.s)) continue;
      for (const t of it.g) count.set(t, (count.get(t) || 0) + 1);
    }
    return [...count.entries()]
      .sort((a, b) => b[1] - a[1])
      .slice(0, 40);
  }, [items, restrictSet]);

  const filtered = useMemo(() => {
    if (!items) return [];
    const nq = normalize(q);
    const hasQuery = nq.length > 0;

    type Scored = { item: IndexItem; score: number };
    const out: Scored[] = [];

    for (const it of items) {
      if (restrictSet && !restrictSet.has(it.s)) continue;
      if (cat && it.c !== cat) continue;
      if (risks.length > 0 && !risks.includes(it.r)) continue;
      if (noDrowsy && it.d === 1) continue;
      if (symptom && !it.g.includes(symptom)) continue;

      if (!hasQuery) {
        out.push({ item: it, score: 0 });
        continue;
      }

      const name = normalize(it.n);
      let score = -1;
      if (name.startsWith(nq)) score = 100;
      else if (name.includes(nq)) score = 80;
      else if (it.i.some((x) => normalize(x).includes(nq))) score = 60;
      else if (it.g.some((x) => normalize(x).includes(nq))) score = 40;
      else if (normalize(it.m).includes(nq)) score = 20;
      else if (normalize(it.sl || '').includes(nq)) score = 20;
      if (score >= 0) out.push({ item: it, score });
    }

    if (sort === 'name') {
      out.sort((a, b) => a.item.n.localeCompare(b.item.n, 'ja'));
    } else if (sort === 'risk-asc') {
      out.sort((a, b) => riskSeverity(a.item.r) - riskSeverity(b.item.r));
    } else if (sort === 'risk-desc') {
      out.sort((a, b) => riskSeverity(b.item.r) - riskSeverity(a.item.r));
    } else if (hasQuery) {
      out.sort((a, b) => b.score - a.score);
    }
    return out.map((s) => s.item);
  }, [items, q, cat, risks, noDrowsy, symptom, sort, restrictSet]);

  useEffect(() => {
    setVisible(PAGE_SIZE);
  }, [q, cat, risks, noDrowsy, symptom, sort]);

  const toggleRisk = useCallback((value: number) => {
    setRisks((prev) =>
      prev.includes(value) ? prev.filter((v) => v !== value) : [...prev, value]
    );
    trackEvent('explorer_filter', { type: 'risk', value: String(value) });
  }, []);

  const clearAll = () => {
    setQ('');
    setCat('');
    setRisks([]);
    setNoDrowsy(false);
    setSymptom('');
    setSort('rec');
  };

  const catLabel = cat ? categories.find((c) => c.id === cat)?.label : '';

  // 条件バーの「条件を変更」: 絞り込みパネルまで戻る
  const scrollToPanel = useCallback(() => {
    panelRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    trackEvent('explorer_filter', { type: 'reopen_panel', value: '1' });
  }, []);

  // 条件バーに並べるチップ(✕ で個別に解除できる)
  const conditionChips = useMemo(() => {
    const list: { key: string; label: string; remove: () => void }[] = [];
    if (q.trim())
      list.push({ key: 'q', label: `「${q.trim()}」`, remove: () => setQ('') });
    if (cat)
      list.push({
        key: 'cat',
        label: catLabel || '分類',
        remove: () => setCat(''),
      });
    if (symptom)
      list.push({ key: 'sym', label: symptom, remove: () => setSymptom('') });
    for (const r of risks)
      list.push({
        key: `risk-${r}`,
        label: riskLabel(r),
        remove: () => toggleRisk(r),
      });
    if (noDrowsy)
      list.push({
        key: 'drowsy',
        label: '眠くなる成分なし',
        remove: () => setNoDrowsy(false),
      });
    return list;
  }, [q, cat, catLabel, symptom, risks, noDrowsy, toggleRisk]);

  const showBar = hasCondition && barVisible;

  return (
    <>
      {/* ===== 検索・しぼり込みパネル ===== */}
      {/* 追従させない。縦に長いので、追従させると結果一覧を覆ってしまう */}
      <section
        ref={panelRef}
        className="scroll-mt-20 rounded-2xl border border-gray-300 bg-white p-4 sm:p-5 md:p-7"
      >
        {/* キーワード検索 */}
        <label className="block">
          <span className={LABEL_CLASS}>名前・成分で探す</span>
          <span className="relative block">
            <svg
              aria-hidden="true"
              className="pointer-events-none absolute left-4 top-1/2 h-6 w-6 -translate-y-1/2 text-brand"
              xmlns="http://www.w3.org/2000/svg"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2.2"
              strokeLinecap="round"
            >
              <circle cx="11" cy="11" r="7" />
              <path d="m20 20-3.5-3.5" />
            </svg>
            <input
              type="search"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder={placeholder}
              aria-label="市販薬を検索"
              className="h-14 w-full rounded-xl border-2 border-brand bg-white pl-12 pr-4 text-lg text-brand-ink placeholder:text-gray-500 focus:outline-none focus:ring-4 focus:ring-brand/20"
            />
          </span>
          <span className="mt-1.5 block text-sm text-gray-600">
            例：バファリン、ロキソプロフェン。入力すると、すぐ下に結果が出ます。
          </span>
        </label>

        {/* 症状・薬の種類 */}
        <div className="mt-5 grid grid-cols-1 gap-4 sm:grid-cols-2">
          <label className="block">
            <span className={LABEL_CLASS}>症状でしぼる</span>
            <select
              value={symptom}
              onChange={(e) => {
                setSymptom(e.target.value);
                trackEvent('explorer_filter', {
                  type: 'symptom',
                  value: e.target.value,
                });
              }}
              aria-label="症状で絞り込み"
              className={SELECT_CLASS}
            >
              <option value="">すべての症状</option>
              {symptomOptions.map(([t, n]) => (
                <option key={t} value={t}>
                  {t}（{n.toLocaleString()}品）
                </option>
              ))}
            </select>
          </label>

          <label className="block">
            <span className={LABEL_CLASS}>薬の種類でしぼる</span>
            <select
              value={cat}
              onChange={(e) => {
                setCat(e.target.value);
                trackEvent('explorer_filter', {
                  type: 'cat',
                  value: e.target.value,
                });
              }}
              aria-label="分類で絞り込み"
              className={SELECT_CLASS}
            >
              <option value="">すべての種類</option>
              {categories.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.label}（{c.count.toLocaleString()}品）
                </option>
              ))}
            </select>
          </label>
        </div>

        {/* リスク区分(いくつでも選べる) */}
        <div className="mt-5" role="group" aria-label="リスク区分で絞り込み">
          <span className={LABEL_CLASS}>
            リスク区分でしぼる
            <span className="ml-2 text-sm font-normal text-gray-600">いくつでも選べます</span>
          </span>
          <div className="flex flex-wrap gap-2">
            {RISK_FILTERS.map((rf) => {
              const on = risks.includes(rf.value);
              return (
                <button
                  key={rf.value}
                  type="button"
                  onClick={() => toggleRisk(rf.value)}
                  aria-pressed={on}
                  className={toggleClass(on)}
                >
                  {on && <Check />}
                  {rf.label}
                </button>
              );
            })}
          </div>
        </div>

        {/* 眠くなる成分 */}
        <div className="mt-5">
          <span className={LABEL_CLASS}>眠くなる成分</span>
          <button
            type="button"
            onClick={() => {
              setNoDrowsy((v) => !v);
              trackEvent('explorer_filter', {
                type: 'no_drowsy',
                value: String(!noDrowsy),
              });
            }}
            aria-pressed={noDrowsy}
            className={toggleClass(noDrowsy)}
          >
            {noDrowsy && <Check />}
            入っていない薬だけ
          </button>
        </div>
      </section>

      {/* パネル通過の検知点。条件バーの出し入れに使う */}
      <div ref={sentinelRef} aria-hidden="true" className="h-px w-full" />

      <div className="mb-8" />

      {/* ===== 条件バー(スクロール時のみ固定表示) ===== */}
      {/* position:fixed なのでレイアウトを押し下げない = 高さが変わっても表示が跳ねない */}
      {showBar && (
        <div className="fixed inset-x-0 top-16 z-30 border-b border-gray-300 bg-white/95 shadow-sm backdrop-blur">
          <div className="container-wide flex items-center gap-3 py-2">
            <span className="flex-shrink-0 text-base font-bold text-brand-ink">
              {filtered.length.toLocaleString()}
              <span className="text-sm">件</span>
            </span>

            <div className="flex min-w-0 flex-1 items-center gap-1.5 overflow-x-auto">
              {conditionChips.map((chip) => (
                <span
                  key={chip.key}
                  className="inline-flex flex-shrink-0 items-center rounded-full bg-brand-light px-3 py-1.5 text-sm font-bold text-brand-deep"
                >
                  {chip.label}
                </span>
              ))}
            </div>

            <button
              type="button"
              onClick={scrollToPanel}
              className="flex min-h-[44px] flex-shrink-0 items-center rounded-xl border border-gray-400 bg-white px-3 text-sm font-bold text-brand-ink hover:border-brand"
            >
              条件を変える
            </button>
          </div>
        </div>
      )}

      {/* ===== 結果一覧 ===== */}
      {isFiltering && (
        <section aria-live="polite">
          {loadError && (
            <p className="text-base text-gray-700">
              検索データの読み込みに失敗しました。ページを再読み込みしてお試しください。
            </p>
          )}
          {!loadError && !items && (
            <p className="text-base text-gray-600">検索データを読み込み中…</p>
          )}

          {items && (
            <>
              {/* 件数と、しぼり込み中の条件(条件入力中のみ。未入力時は呼び出し側の見出しを使う) */}
              {hasCondition && (
                <div className="mb-4 rounded-2xl border border-gray-300 bg-white p-4 sm:p-5">
                  <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
                    <h2 className="text-xl font-bold text-brand-ink">
                      検索結果{' '}
                      <span className="text-3xl font-extrabold text-brand-dark">
                        {filtered.length.toLocaleString()}
                      </span>
                      <span className="ml-0.5 text-lg">件</span>
                    </h2>
                    <label className="flex items-center gap-2 text-base text-brand-ink">
                      <span className="font-bold">並び順</span>
                      <select
                        value={sort}
                        onChange={(e) => setSort(e.target.value as SortKey)}
                        aria-label="並び替え"
                        className="min-h-[44px] rounded-xl border border-gray-400 bg-white px-2 text-base text-brand-ink focus:border-brand focus:outline-none"
                      >
                        <option value="rec">標準</option>
                        <option value="name">名前順</option>
                        <option value="risk-asc">リスク区分が低い順</option>
                        <option value="risk-desc">リスク区分が高い順</option>
                      </select>
                    </label>
                  </div>

                  <div className="mt-3 border-t border-gray-200 pt-3">
                    <p className="mb-2 text-sm font-bold text-gray-700">
                      しぼり込み中の条件（✕ で外せます）
                    </p>
                    <div className="flex flex-wrap items-center gap-2">
                      {conditionChips.map((chip) => (
                        <button
                          key={chip.key}
                          type="button"
                          onClick={chip.remove}
                          aria-label={`${chip.label}の条件を外す`}
                          className="inline-flex min-h-[44px] items-center gap-1.5 rounded-full border border-brand bg-brand-light py-1 pl-4 pr-3 text-base font-bold text-brand-deep hover:bg-white"
                        >
                          {chip.label}
                          <Cross />
                        </button>
                      ))}
                      {conditionChips.length > 1 && (
                        <button
                          type="button"
                          onClick={clearAll}
                          className="min-h-[44px] px-2 text-base font-bold text-brand-ink underline underline-offset-4"
                        >
                          すべて外す
                        </button>
                      )}
                    </div>
                  </div>
                </div>
              )}

              {filtered.length === 0 && (
                <div className="card-static p-6 text-center">
                  <p className="mb-2 text-lg font-bold text-brand-ink">
                    当てはまる薬が見つかりませんでした
                  </p>
                  <p className="text-base text-gray-700">
                    名前を短くするか、上の条件を ✕ で外してお試しください。
                  </p>
                </div>
              )}

              <ul className="grid grid-cols-1 gap-3 md:grid-cols-2 lg:grid-cols-3">
                {filtered.slice(0, visible).map((it) => {
                  const maker = cleanMaker(it.m);
                  const more = (it.ic || 0) - it.i.length;
                  return (
                    <li key={it.s} className="min-w-0">
                      <Link href={`/medicines/${it.s}/`} className="card flex h-full flex-col p-4">
                        {/* 1段目: 商品名(左)と区分(右上)。どのカードでも同じ位置 */}
                        <div className="flex items-start justify-between gap-3">
                          <h3 className="min-w-0 break-words text-lg font-bold leading-snug text-brand-ink">
                            {it.n}
                          </h3>
                          <span className={`flex-none ${riskBadgeClass(it.r)}`}>{riskLabel(it.r)}</span>
                        </div>

                        {/* 2段目: 使いみち・主な成分・メーカー。無い項目も行は残して位置をそろえる */}
                        <dl className="mt-3 space-y-1.5 text-base leading-snug">
                          <div className="flex gap-2">
                            <dt className="w-[4.5em] flex-none text-sm leading-6 text-gray-600">使いみち</dt>
                            <dd className="min-w-0 flex-1 text-gray-900">
                              {it.g.length > 0 ? it.g.slice(0, 3).join('・') : '製品ページで確認できます'}
                            </dd>
                          </div>
                          <div className="flex gap-2">
                            <dt className="w-[4.5em] flex-none text-sm leading-6 text-gray-600">主な成分</dt>
                            <dd className="min-w-0 flex-1 break-words text-gray-900">
                              {it.i.length > 0
                                ? it.i.join('、') + (more > 0 ? ` ほか${more}成分` : '')
                                : '製品ページで確認できます'}
                            </dd>
                          </div>
                          <div className="flex gap-2">
                            <dt className="w-[4.5em] flex-none text-sm leading-6 text-gray-600">メーカー</dt>
                            <dd className="min-w-0 flex-1 text-gray-900">{maker || '—'}</dd>
                          </div>
                        </dl>

                        {/* 注意: 眠くなる成分(赤は注意にだけ使う) */}
                        {it.d === 1 && (
                          <p className="mt-3 flex items-center gap-1.5 text-base font-bold text-alert">
                            <svg aria-hidden="true" className="h-5 w-5 flex-none" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                              <path d="M12 3 2 20h20L12 3z" />
                              <path d="M12 10v4M12 17.5v.01" />
                            </svg>
                            眠くなる成分が入っています
                          </p>
                        )}

                        <span className="mt-auto pt-3 text-base font-bold text-brand-ink">
                          成分・注意を見る ›
                        </span>
                      </Link>
                    </li>
                  );
                })}
              </ul>

              {filtered.length > visible && (
                <div className="mt-6 text-center">
                  <button
                    type="button"
                    onClick={() => setVisible((v) => v + PAGE_SIZE)}
                    className="btn-primary min-h-[52px] px-8 py-3 text-lg"
                  >
                    続きを見る（残り{(filtered.length - visible).toLocaleString()}件）
                  </button>
                </div>
              )}
            </>
          )}
        </section>
      )}

      {/* ===== 絞り込みなし: カテゴリ別一覧(サーバーレンダリング) ===== */}
      <div className={isFiltering ? 'hidden' : ''}>{children}</div>
    </>
  );
}
