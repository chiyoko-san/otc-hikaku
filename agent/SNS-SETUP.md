# SNS 投稿エージェントの鍵の入れ方

鍵を入れた SNS にだけ投稿します（X だけ、Threads だけでも動きます）。
鍵を入れる場所は、どちらも GitHub の **Settings → Secrets and variables → Actions → New repository secret** です。

画面の名前は X・Meta 側の変更で変わることがあります。見つからないときは、その画面の写真を Claude に送ってください。

## 投稿は1日3本

| 時間帯 | 中身 | X のリンク |
|---|---|---|
| 朝（7時ごろ） | 上乗せ料金・制度の話 | なし |
| 昼（12時ごろ） | 薬の豆知識 | なし |
| 夜（19時ごろ） | 文献紹介（論文を1本、わかりやすく） | あり（論文のページへ） |

GitHub の定時は数時間遅れることがあります。遅れても、朝・昼・夜の中身は入れ替わりません。

## X（リンクなしは1本 0.015ドル、リンクありは1本 0.20ドル。1日3本で月 約7ドル）

リンクを付けるのは夜の文献紹介だけです（出典を示すため）。朝と昼は本文にリンクを入れません。

1. https://console.x.com/ に、サイト用の X アカウントでログインする
2. アプリを1つ作る（名前は何でもよい）
3. アプリの「User authentication settings」で、権限（App permissions）を **Read and write** にして保存する
4. 「Keys and tokens」で次の4つを発行する（権限を変えたあとに発行したものを使う）
   - API Key → Secrets の `X_API_KEY`
   - API Key Secret → `X_API_SECRET`
   - Access Token → `X_ACCESS_TOKEN`
   - Access Token Secret → `X_ACCESS_SECRET`
5. クレジットを買う（1日3本で月 約7ドル。まず10ドルほど入れておけば1か月もちます）
6. X のプロフィールに、サイトのURL（https://www.kusuri-compass.com/）と「投稿は自動で作成しています」の一文を入れる

## Threads（無料）

1. https://developers.facebook.com/ にログインし、「アプリを作成」→ 用途で **Threads API にアクセス** を選ぶ
2. アプリの「ユースケース」→ Threads API →「アクセス許可」で `threads_basic` と `threads_content_publish` を追加する
3. 同じ画面の「設定」で、**Threads テスター** にサイト用の Threads アカウントを追加する
4. Threads アプリ（スマホ）の 設定 → アカウント → ウェブサイトのアクセス許可 → 招待 で、その招待を承認する
5. 3 の画面にある **ユーザートークン生成ツール** でトークンを作る → Secrets の `THREADS_ACCESS_TOKEN`

Threads の鍵は60日で切れます。
- 何もしない場合: 切れた日に、ラベル `sns-agent` の Issue で知らせます。5 をやり直して入れ直してください。
- 自動で延ばしたい場合: GitHub の Settings（自分のアカウント）→ Developer settings → Fine-grained tokens で、
  このリポジトリだけ・権限「Secrets: Read and write」の鍵を作り、Secrets の `SECRETS_PAT` に入れる（毎週月曜に延ばします）

## 試し方

1. Actions →「SNS agent」→ Run workflow → mode = **dryrun**（投稿しない）、slot = 見たい時間帯（night が文献紹介）
2. 実行結果の Summary に X と Threads の文章が出る。画像はページ下の Artifacts「sns-agent」
3. よければ mode = **run** で1回投稿してみる。以後は毎日 朝・昼・夜の3回、自動で動く

夜の文献紹介は、探す成分を `data/sns/lit-topics.json` に並べています（足す・減らすのはここ）。

止めたいとき: Actions →「SNS agent」→ 右上の「…」→ Disable workflow
