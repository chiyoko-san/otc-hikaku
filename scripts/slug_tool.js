// 使い方: node scripts/slug_tool.js <slug.js のあるフォルダ> < names.json > slugs.json
// lib/slug.ts をコンパイルしたもの（サイトと同じ関数）で、名前の並びから「もとの slug」と「重なりをよけた slug」を出す。
// scripts/export_medicines.py の rename-apply が、検索に出ている薬の URL が変わらないことを確かめるのに使う。
const path = require('path');
const { medicineNameToSlug, uniquifySlug } = require(path.resolve(process.argv[2], 'slug.js'));
let buf = '';
process.stdin.on('data', (d) => (buf += d));
process.stdin.on('end', () => {
  const names = JSON.parse(buf);
  const existing = new Set();
  const out = names.map((n) => {
    const base = medicineNameToSlug(n);
    return [base, uniquifySlug(base, existing)];
  });
  process.stdout.write(JSON.stringify(out));
});
