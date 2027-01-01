// 配置先: lib/symptom-summary.ts
//
// 症状ページ（/symptoms/<slug>/）の最初の1画面に出す「この症状の市販薬に使われる主な成分」を決める。
//
// 2026-12-27 作り直し（3版目）:
//   1版目は「入っている製品の数が多い順」に数えただけで、実データでは
//   「発熱」「頭痛」の1位が無水カフェイン、「水虫」は抗真菌成分が1つも出なかった。
//   品数が多い成分 ≠ その症状に使う成分 なので、数えるだけの方式はやめた。
//
//   いまの方式:
//   ・厚生労働省の「製造販売承認基準」で、その症状の効能に結びつく成分として
//     載っているものだけを候補にする（下の GROUPS。基準の文書を実際に読んで確かめた分だけ）。
//   ・候補のうち、その症状の市販薬に実際に入っている品数が多い順に最大3つ出す。
//   ・基準を確かめられていない症状では枠を出さない。確かめたら GROUPS と SYMPTOM_GROUPS に足す。
//
// 2027-01-01 追加: 便秘・乗物酔い・虫刺され・かゆみ。
//   根拠は厚生労働省が出している承認基準の英訳（日本語の原本の表は見つけられていない）。
//   成分名は英語の表から日本語名に置き換えた。表に無い成分（ピコスルファート、ベタメタゾン吉草酸エステル など）は入れていない。
//   まだ枠を出していない症状と理由:
//   ・水虫: 基準（平成10年）にブテナフィン・テルビナフィン・ビホナゾールが無く、いちばん使われている成分が抜けた枠になるため
//   ・眼精疲労・目のかゆみ: 眼科用薬の基準は、どの成分がどの効能に結びつくかを表から読み取れなかったため
//   ・口内炎・肌荒れ: 専用の基準が無い
//   薬の事実は新しく書かない。成分名と品数は data/medicines.json から数えるだけ。

import type { Medicine } from '@/types';
import { getAllIngredients } from './medicines';
import { normalizeIngredientName } from './slug';

export type TopIngredient = {
  /** 成分名（成分ページと同じ表記） */
  name: string;
  /** 成分ページがあればそのパス */
  href: string | null;
  /** この症状の市販薬のうち、この成分が入っている製品の数 */
  count: number;
};

export type SymptomSource = { label: string; url: string };

export type SymptomSummary = {
  items: TopIngredient[];
  sources: SymptomSource[];
};

type Group = { source: SymptomSource; names: string[] };

// 承認基準に載っている成分（medicines.json の表記に合わせてある）
const GROUPS: Record<string, Group> = {
  // 解熱鎮痛薬製造販売承認基準 Ⅰ欄。効能: 頭痛・咽喉痛・関節痛・神経痛・腰痛・筋肉痛・肩こり痛・月経痛の鎮痛、発熱時の解熱
  analgesic: {
    source: {
      label: '解熱鎮痛薬製造販売承認基準（厚生労働省）',
      url: 'https://www.mhlw.go.jp/file/06-Seisakujouhou-11120000-Iyakushokuhinkyoku/0000092777.pdf',
    },
    names: ['アセトアミノフェン', 'イブプロフェン', 'エテンザミド', 'アスピリン', 'イソプロピルアンチピリン'],
  },
  // 外用鎮痛消炎薬製造販売承認基準 Ⅰ欄。効能: 筋肉痛、腰痛、関節痛、肩こり など
  topicalAnalgesic: {
    source: {
      label: '外用鎮痛消炎薬製造販売承認基準（厚生労働省）',
      url: 'https://www.mhlw.go.jp/content/ityousyouninkijun.pdf',
    },
    names: ['インドメタシン', 'フェルビナク', 'サリチル酸メチル', 'サリチル酸グリコール'],
  },
  // 鎮咳去痰薬製造販売承認基準 Ⅰ欄・Ⅱ欄・Ⅲ欄（「せき」の効能に結びつく欄）
  cough: {
    source: {
      label: '鎮咳去痰薬製造販売承認基準（厚生労働省）',
      url: 'https://www.mhlw.go.jp/file/06-Seisakujouhou-11120000-Iyakushokuhinkyoku/0000092779.pdf',
    },
    names: [
      'ジヒドロコデインリン酸塩',
      'デキストロメトルファン臭化水素酸塩',
      'チペピジンヒベンズ酸塩',
      'dl-メチルエフェドリン塩酸塩',
      'ノスカピン',
    ],
  },
  // 同 Ⅵ欄（「たん」の効能に結びつく欄）
  sputum: {
    source: {
      label: '鎮咳去痰薬製造販売承認基準（厚生労働省）',
      url: 'https://www.mhlw.go.jp/file/06-Seisakujouhou-11120000-Iyakushokuhinkyoku/0000092779.pdf',
    },
    names: ['グアヤコールスルホン酸カリウム', 'グアイフェネシン', 'ブロムヘキシン塩酸塩', 'L-カルボシステイン'],
  },
  // 鼻炎用内服薬製造販売承認基準 Ⅰ欄・Ⅱ欄。効能: くしゃみ、鼻みず、鼻づまり など
  rhinitis: {
    source: {
      label: '鼻炎用内服薬製造販売承認基準（厚生労働省）',
      url: 'https://www.mhlw.go.jp/file/06-Seisakujouhou-11120000-Iyakushokuhinkyoku/0000092781.pdf',
    },
    names: [
      'クロルフェニラミンマレイン酸塩',
      'd-クロルフェニラミンマレイン酸塩',
      'プソイドエフェドリン塩酸塩',
      'フェニレフリン塩酸塩',
      'ベラドンナ総アルカロイド',
    ],
  },
  // 胃腸薬製造販売承認基準 Ⅰ欄1項。効能: 胃酸過多、胸やけ、胃痛 など
  antacid: {
    source: {
      label: '胃腸薬製造販売承認基準（厚生労働省）',
      url: 'https://www.mhlw.go.jp/content/000514884.pdf',
    },
    names: [
      '炭酸水素Na',
      '沈降炭酸カルシウム',
      '合成ヒドロタルサイト',
      '酸化マグネシウム',
      'メタケイ酸アルミン酸マグネシウム',
      '水酸化マグネシウム',
    ],
  },
  // 同 Ⅴ欄・Ⅵ欄1項。効能: 下痢、腹痛を伴う下痢 など
  antidiarrheal: {
    source: {
      label: '胃腸薬製造販売承認基準（厚生労働省）',
      url: 'https://www.mhlw.go.jp/content/000514884.pdf',
    },
    names: ['タンニン酸ベルベリン', 'ベルベリン塩化物', '次硝酸ビスマス', 'タンニン酸アルブミン', '木クレオソート', 'ロートエキス'],
  },
  // 瀉下薬製造販売承認基準 表1 A欄（Ⅰ〜Ⅴ群）。効能: 便秘、便秘に伴う症状の緩和
  laxative: {
    source: {
      label: '瀉下薬製造販売承認基準（厚生労働省・英訳）',
      url: 'https://www.mhlw.go.jp/file/06-Seisakujouhou-11120000-Iyakushokuhinkyoku/0000098790.pdf',
    },
    names: [
      'センナ',
      'ダイオウ',
      'ビサコジル',
      '酸化マグネシウム',
      'アロエ',
      'センノシド',
      'ケンゴシ',
      '水酸化マグネシウム',
      'ジオクチルソジウムスルホサクシネート',
      'センナ実',
      'プランタゴ・オバタ種皮',
      '硫酸Na',
      '硫酸マグネシウム',
      'マルツエキス',
    ],
  },
  // 鎮暈薬製造販売承認基準 表1 Ⅰ欄（抗ヒスタミン成分など）とⅡ欄1群（スコポラミン）。効能: 乗物酔いによるめまい・吐き気・頭痛の予防及び緩和
  antivertigo: {
    source: {
      label: '鎮暈薬製造販売承認基準（厚生労働省・英訳）',
      url: 'https://www.mhlw.go.jp/file/06-Seisakujouhou-11120000-Iyakushokuhinkyoku/0000098790.pdf',
    },
    names: [
      'メクリジン塩酸塩',
      'スコポラミン臭化水素酸塩',
      'd-クロルフェニラミンマレイン酸塩',
      'クロルフェニラミンマレイン酸塩',
      'ジフェンヒドラミンサリチル酸塩',
      'フェニラミンマレイン酸塩',
      'ジメンヒドリナート',
      'プロメタジン塩酸塩',
      'ジフェニドール塩酸塩',
      'ジフェンヒドラミン塩酸塩',
    ],
  },
  // 鎮痒消炎薬製造販売承認基準 Ⅰ欄（ステロイド）とⅡ欄（抗ヒスタミン）。効能: 湿疹、皮膚炎、あせも、かぶれ、かゆみ、しもやけ、虫さされ、じんましん
  antipruritic: {
    source: {
      label: '鎮痒消炎薬製造販売承認基準（厚生労働省・英訳）',
      url: 'https://www.mhlw.go.jp/file/06-Seisakujouhou-11120000-Iyakushokuhinkyoku/0000098790.pdf',
    },
    names: [
      'ジフェンヒドラミン塩酸塩',
      'ジフェンヒドラミン',
      'クロルフェニラミンマレイン酸塩',
      'クロルフェニラミン',
      'プレドニゾロン吉草酸エステル酢酸エステル',
      'ヒドロコルチゾン酢酸エステル',
      'プレドニゾロン酢酸エステル',
      'デキサメタゾン酢酸エステル',
      'ヒドロコルチゾン酪酸エステル',
      'ヒドロコルチゾン',
      'プレドニゾロン',
      'デキサメタゾン',
      'コルチゾン酢酸エステル',
      'イソチペンジル塩酸塩',
    ],
  },
};

// 症状名 → 候補にする成分の集まり。ここに無い症状では枠を出さない
const SYMPTOM_GROUPS: Record<string, string[]> = {
  発熱: ['analgesic'],
  頭痛: ['analgesic'],
  月経痛: ['analgesic'],
  神経痛: ['analgesic'],
  のど痛: ['analgesic'],
  筋肉痛: ['analgesic', 'topicalAnalgesic'],
  関節痛: ['analgesic', 'topicalAnalgesic'],
  腰痛: ['analgesic', 'topicalAnalgesic'],
  せき: ['cough'],
  たん: ['sputum'],
  鼻水: ['rhinitis'],
  鼻づまり: ['rhinitis'],
  胸やけ: ['antacid'],
  胃痛: ['antacid'],
  下痢: ['antidiarrheal'],
  便秘: ['laxative'],
  乗物酔い: ['antivertigo'],
  虫刺され: ['antipruritic'],
  かゆみ: ['antipruritic'],
};

// medicines.json の表記ゆれを、上の表記にそろえる
const ALIASES: Record<string, string> = {
  アセチルサリチル酸: 'アスピリン',
  マレイン酸クロルフェニラミン: 'クロルフェニラミンマレイン酸塩',
  'd-マレイン酸クロルフェニラミン': 'd-クロルフェニラミンマレイン酸塩',
  'd−クロルフェニラミンマレイン酸塩': 'd-クロルフェニラミンマレイン酸塩',
  塩酸プソイドエフェドリン: 'プソイドエフェドリン塩酸塩',
  塩酸フェニレフリン: 'フェニレフリン塩酸塩',
  ロートエキス3倍散: 'ロートエキス',
  ロートエキス散: 'ロートエキス',
  カルボシステイン: 'L-カルボシステイン',
  炭酸水素ナトリウム: '炭酸水素Na',
  センナ末: 'センナ',
  ダイオウ末: 'ダイオウ',
  アロエ末: 'アロエ',
  ケンゴシ末: 'ケンゴシ',
  センナ実末: 'センナ実',
  センナジツ末: 'センナ実',
  'プランタゴ・オバタ種皮末': 'プランタゴ・オバタ種皮',
  塩酸メクリジン: 'メクリジン塩酸塩',
  マレイン酸フェニラミン: 'フェニラミンマレイン酸塩',
  塩酸ジフェンヒドラミン: 'ジフェンヒドラミン塩酸塩',
};

/** 枠を出す最低の品数 */
const MIN_PRODUCTS = 10;
/** 並べる成分は、少なくともこの品数に入っていること */
const MIN_COUNT = 3;
/** 成分が1つしか残らないときは「比べる」にならないので出さない */
const MIN_ITEMS = 2;

const EMPTY: SymptomSummary = { items: [], sources: [] };

export function getSymptomSummary(
  symptomName: string,
  meds: Medicine[],
  n = 3
): SymptomSummary {
  const groupKeys = SYMPTOM_GROUPS[symptomName];
  if (!groupKeys || meds.length < MIN_PRODUCTS) return EMPTY;

  // 候補の成分名 → どの基準に載っているか
  const sourceByName = new Map<string, SymptomSource>();
  for (const key of groupKeys) {
    for (const name of GROUPS[key].names) sourceByName.set(name, GROUPS[key].source);
  }

  const counts = new Map<string, number>();
  for (const m of meds) {
    // 1つの製品で同じ成分を2回数えない
    const names = new Set<string>();
    for (const raw of m.ings || []) {
      const norm = normalizeIngredientName(raw);
      const name = ALIASES[norm] ?? norm;
      if (sourceByName.has(name)) names.add(name);
    }
    names.forEach((name) => counts.set(name, (counts.get(name) ?? 0) + 1));
  }

  const slugByName = new Map(getAllIngredients().map((i) => [i.name, i.slug]));

  const items = Array.from(counts.entries())
    .filter(([, c]) => c >= MIN_COUNT)
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], 'ja'))
    .slice(0, n)
    .map(([name, count]) => {
      const slug = slugByName.get(name);
      return { name, count, href: slug ? `/ingredients/${slug}/` : null };
    });
  if (items.length < MIN_ITEMS) return EMPTY;

  // 出した成分の出典だけを、重複なしで並べる
  const sources: SymptomSource[] = [];
  for (const it of items) {
    const s = sourceByName.get(it.name)!;
    if (!sources.some((x) => x.url === s.url)) sources.push(s);
  }
  return { items, sources };
}
