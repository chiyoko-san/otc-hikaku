// 配置先: lib/symptom-categories.ts
//
// トップページと「症状から探す」ページで使う、症状の大きな分類（悩み・体の部位別の10個）。
// 2026-12-30 追加（UI・UX改善の試し版）。
// - ここに書くのは「どの症状ページをどの分類に並べるか」だけ。薬の情報は持たない。
// - 症状の名前は data/medicines.json の symptoms と同じ表記にする。該当する症状ページが無い名前は
//   画面に出さない（resolveSymptomCategories が落とす）。
// - 絵は lib/icon-paths.ts のキー。

import type { Symptom } from '@/types';

export type SymptomCategoryDef = {
  id: string;        // アンカー用（/symptoms/#cat-<id>）
  label: string;     // 画面に出す名前
  icon: string;      // lib/icon-paths.ts のキー
  symptoms: string[]; // 並べる症状（表示順）
};

export const SYMPTOM_CATEGORIES: SymptomCategoryDef[] = [
  { id: 'zutsu', label: '頭痛', icon: 'zutsu', symptoms: ['頭痛'] },
  { id: 'kaze', label: '発熱・かぜ', icon: 'hatsunetsu', symptoms: ['発熱', 'せき', 'たん', 'のど痛'] },
  { id: 'itami', label: '関節痛・腰痛', icon: 'koshi', symptoms: ['関節痛', '腰痛', '筋肉痛', '神経痛', '肩こり'] },
  { id: 'ichou', label: '胃腸の不調', icon: 'i', symptoms: ['胃痛', '胸やけ', '下痢', '便秘'] },
  { id: 'hana', label: '鼻・花粉症', icon: 'hanamizu', symptoms: ['鼻水', '鼻づまり', '花粉症', 'くしゃみ'] },
  { id: 'hifu', label: '肌荒れ・かゆみ', icon: 'hifu', symptoms: ['肌荒れ', 'かゆみ', '虫刺され', '水虫'] },
  { id: 'me', label: '目のトラブル', icon: 'me', symptoms: ['眼精疲労', '目のかゆみ'] },
  { id: 'hiro', label: '疲労', icon: 'hiro', symptoms: ['肉体疲労'] },
  { id: 'josei', label: '女性特有の悩み', icon: 'gekkei', symptoms: ['月経痛', '更年期障害', '月経不順'] },
  { id: 'sonota', label: 'その他', icon: 'jozai', symptoms: ['不眠', '口内炎', '乗物酔い'] },
];

export type SymptomCategory = {
  id: string;
  label: string;
  icon: string;
  symptoms: { name: string; slug: string; count: number }[];
  /** 押したときの行き先。症状が1つならそのページ、2つ以上なら「症状から探す」のその分類の位置 */
  href: string;
};

/** 実際に症状ページがあるものだけに絞って、行き先を決める */
export function resolveSymptomCategories(all: Symptom[]): SymptomCategory[] {
  const by = new Map(all.map((s) => [s.name, s]));
  return SYMPTOM_CATEGORIES.map((c) => {
    const symptoms = c.symptoms
      .map((n) => by.get(n))
      .filter((s): s is Symptom => !!s && s.medicineIds.length > 0)
      .map((s) => ({ name: s.name, slug: s.slug, count: s.medicineIds.length }));
    const href =
      symptoms.length === 1 ? `/symptoms/${symptoms[0].slug}/` : symptoms.length > 1 ? `/symptoms/#cat-${c.id}` : '/symptoms/';
    return { id: c.id, label: c.label, icon: c.icon, symptoms, href };
  });
}
