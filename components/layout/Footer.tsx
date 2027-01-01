import Link from 'next/link';
import { getAllMedicines } from '@/lib/medicines';

export function Footer() {
  // 掲載数はトップページと同じ数え方にそろえる（数字を手で書かない）
  const total = getAllMedicines().length;
  return (
    <footer className="bg-brand-ink text-white">
      <div className="container-wide grid grid-cols-1 gap-8 py-10 md:grid-cols-4">
        <div>
          <div className="mb-2 text-lg font-bold text-white">
            クスリノ<em className="not-italic text-brand-bright">コンパス</em>
          </div>
          <p className="text-sm text-white/80">
            市販薬{total.toLocaleString('ja-JP')}品を成分・効能・リスク区分から無料で比較。広告・案件なし。
          </p>
        </div>
        <div>
          <h3 className="mb-3 text-sm font-bold text-white">探す</h3>
          <ul className="space-y-2 text-sm text-white/85">
            <li><Link href="/switch/">処方薬から探す</Link></li>
            <li><Link href="/medicines/">薬を探す</Link></li>
            <li><Link href="/medicines/index/">薬の一覧（50音順）</Link></li>
            <li><Link href="/symptoms/">症状から選ぶ</Link></li>
            <li><Link href="/ingredients/">成分辞典</Link></li>
            <li><Link href="/akinator/">質問に答えて薬を探す</Link></li>
          </ul>
        </div>
        <div>
          <h3 className="mb-3 text-sm font-bold text-white">読む</h3>
          <ul className="space-y-2 text-sm text-white/85">
            <li><Link href="/columns/">コラム</Link></li>
            <li><Link href="/otc-similar/all/">上乗せ料金の対象77成分</Link></li>
            <li><Link href="/damage-reports/">被害報告一覧</Link></li>
            <li><Link href="/damage-reports/submit/">被害を報告する</Link></li>
          </ul>
        </div>
        <div>
          <h3 className="mb-3 text-sm font-bold text-white">サイトについて</h3>
          <ul className="space-y-2 text-sm text-white/85">
            <li><Link href="/about/">当サイトについて</Link></li>
            <li><Link href="/privacy/">プライバシーポリシー</Link></li>
            <li><Link href="/contact/">お問い合わせ</Link></li>
          </ul>
        </div>
      </div>
      <div className="border-t border-white/20 py-4 text-center text-xs text-white/70">
        © {new Date().getFullYear()} クスリノコンパス. Data source: PMDA.
      </div>
    </footer>
  );
}
