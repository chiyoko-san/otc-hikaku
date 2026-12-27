// 配置先: lib/symptom-summary.ts
//
// 症状ページ（/symptoms/<slug>/）の最初の1画面に出す「よく使われている成分 上位3つ」を決める。
//
// 2026-12-27: 症状ページを「1画面に1症状・成分Top3＋次の一歩1つ」の形に作り直した。
//   ・数えるのは、その症状に適応のある市販薬（機能性表示食品は除く）に配合されている成分。
//   ・ビタミン・カフェイン・生薬エキスなど、多くの配合剤に横断的に入る成分は
//     lib/ingredientWeights.ts の excluded 判定で除く（どの症状でも上位に来てしまうため）。
//   ・順位は「配合されている製品の数」。効き目の強さや、おすすめの順ではない。
//   薬の事実は新しく書かず、data/medicines.json の成分表記から数えるだけ。

import type { Medicine } from '@/types';
import { getAllIngredients } from './medicines';
import { normalizeIngredientName } from './slug';
import { getIngredientTier } from './ingredientWeights';

export type TopIngredient = {
  /** 正規化済みの成分名（成分ページと同じ表記） */
  name: string;
  /** 成分ページがあればそのパス */
  href: string | null;
  /** この症状の市販薬のうち、この成分が入っている製品の数 */
  count: number;
};

// 2026-12-27 修正: 主成分だけを数える。
//   最初の版は excluded だけを除いていたため、実データでは「発熱」「頭痛」の1位が
//   無水カフェインになった（カフェインは secondary）。また medicines.json の成分表記は
//   「〜Na」「VB6」などに縮めてあり、ingredientWeights の一覧（「〜ナトリウム」）と
//   一致せずビタミンが残った。ここでは表記を戻したうえで判定し、略記のビタミンも除く。
const VITAMIN_LIKE =
  /^V[A-Z]\d*$|V[A-Z]\d*$|リボフラビン|チアミン|ピリドキシ|ピリドキサール|コバラミン|コバマミド|アスコルビン酸|トコフェロール|パントテン酸|パンテノール|ニコチン酸|レチノール|カルシフェロール|メントール|ハッカ油|オリザノール/;

function isAuxiliary(raw: string, name: string): boolean {
  const longForm = name
    .replace(/Na$/, 'ナトリウム')
    .replace(/Ca$/, 'カルシウム')
    .replace(/Mg$/, 'マグネシウム')
    .replace(/K$/, 'カリウム');
  for (const v of [raw, name, longForm]) {
    if (getIngredientTier(v) !== 'primary') return true;
  }
  return VITAMIN_LIKE.test(name);
}

/** 上位成分を出す最低の品数。これより少ない症状では「よく入っている」と言えない */
export const MIN_PRODUCTS_FOR_TOP = 10;
/** 1位の成分が、その症状の薬のこの割合以上に入っていること（ばらけている症状では出さない） */
const MIN_TOP_SHARE = 0.08;
/** 並べる成分は、少なくともこの品数に入っていること */
const MIN_COUNT = 3;

export function getTopIngredients(meds: Medicine[], n = 3): TopIngredient[] {
  const counts = new Map<string, number>();
  for (const m of meds) {
    // 1つの製品で同じ成分を2回数えない
    const names = new Set<string>();
    for (const raw of m.ings || []) {
      const name = normalizeIngredientName(raw);
      if (!name || isAuxiliary(raw, name)) continue;
      names.add(name);
    }
    names.forEach((name) => counts.set(name, (counts.get(name) ?? 0) + 1));
  }

  const slugByName = new Map(getAllIngredients().map((i) => [i.name, i.slug]));

  if (meds.length < MIN_PRODUCTS_FOR_TOP) return [];
  const sorted = Array.from(counts.entries()).sort(
    (a, b) => b[1] - a[1] || a[0].localeCompare(b[0], 'ja')
  );
  if (sorted.length === 0 || sorted[0][1] / meds.length < MIN_TOP_SHARE) return [];

  return sorted
    .filter(([, c]) => c >= MIN_COUNT)
    .slice(0, n)
    .map(([name, count]) => {
      const slug = slugByName.get(name);
      return { name, count, href: slug ? `/ingredients/${slug}/` : null };
    });
}
