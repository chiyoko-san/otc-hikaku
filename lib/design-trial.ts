// 配置先: lib/design-trial.ts
//
// 2027-01-01 他社サイトのデザイン調査をもとにした、トップページの試し版の切り替え。
// 3つの試し版（A・B・C）は、このファイルの値だけが違う。ほかのコードは3つとも同じ。
//   whiteHeader: 上の帯を深緑から白にする（他社12ページ中10ページが白か帯なし）
//   bands:       区切りごとに「白」と「薄い緑」の地を交互に敷く（他社6ページの型）
//   art:         絵を入れる（最初の画面のイラスト、症状の色つきの丸）。他社に画像0枚のページは無い
//   compact:     トップを短くする（「今日の薬」をたたむ）。薬を探す他社サイトは画面3枚分未満
// 試し版D（青ベース）: 値はCと同じ。色は tailwind.config.ts と app/globals.css で青に変えている。
export const TRIAL = {
  whiteHeader: true,
  bands: true,
  art: true,
  compact: true,
} as const;

// 2027-01-02 処方薬ページ（/switch/○○/）の区切りの試し版。'a'｜'b'｜'c'｜'d'｜'e'｜null（今の形）。
// 中身は components/switch/SwitchSection.tsx。3つの試し版はこの値だけが違う。
export const SWITCH_TRIAL: 'a' | 'b' | 'c' | 'd' | 'e' | null = 'e';

// 試し版e の帯の色（0〜3）。中身は components/switch/SwitchSection.tsx の BANDS。
export const SWITCH_BAND: 0 | 1 | 2 | 3 = 0;
