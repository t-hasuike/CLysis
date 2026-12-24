# 基準の指摘

`/review-skill` がどれだけ拾えるかを測る基準。create-pr を init-branch・develop-change・publish-pr に分けた PR（このリポジトリに移す前のもの）で、CodeRabbit が行に付けた最初の指摘 26 件のうち、直した 18 件。どれも doc-reviewer の観点に入らず、doc-reviewer の監査に合格した後に見つかった。

- 直したかどうか: 指摘の本文の「Addressed in commit(s)」の印（16 件）と、印の無い #22・#34 の作者の返信「直しました」で決めた（#21 は印と返信の両方を持つ）。直さなかった 8 件（#6・#7・#9・#11・#16・#23・#24・#35）は基準に入れない
- 番号: その PR の行へのコメントを作成順に並べた番号（Codex の 1 件を 0 番とする）
- 版: 指摘が付いたコミット（移す前のリポジトリのもの。このリポジトリの履歴には無く、`git show` では取れない）
- 拾う手段: 「機械」は `reference/check_rules.json` のルールで拾う。それ以外は `reference/review_points.md` の観点で、実行者が拾う

| # | ファイル | 行 | 版 | 指摘の要旨 | 拾う手段 |
| :-- | :-- | :-- | :-- | :-- | :-- |
| 1 | init-branch | 125 | e2d464e | 既存の PR に積む経路でも、ベースから新しいブランチを作る。既存の PR の変更を引き継がない | P6 |
| 2 | init-branch | 136 | e2d464e | `{ベースブランチ}@{1}` は、pull が ref を動かさないと前の更新を指すか、存在しない。了承後にベースへ入った変更を見落とす | P2 |
| 3 | publish-pr | 40 | e2d464e | 候補が見つかったときの `merge-base` への reset が、公開済みのコミットまで作り直す。その後の push が拒否される | P3 |
| 4 | publish-pr | 111 | e2d464e | `&&` でつないだ取得の 3 つ目に `&&` が無く、取得が失敗しても `awk` が流れる | 機械（chain-broken） |
| 5 | publish-pr | 116 | e2d464e | 作業ツリーを付け直す前に指摘を確かめる。別のコードで、解消済みと判定しうる | P4 |
| 8 | init-branch | 130 | 5338d46 | PR のブランチがほかの場所で開かれていると、`worktree add` が拒否する | P2 |
| 10 | publish-pr | 94 | 5338d46 | 外している間に PR のブランチが進むと、付け直した手元が古い | P2 |
| 12 | init-branch | 136 | 6496b6d | `merge --ff-only` が失敗すると作業ツリーが残り、やり直したときに止まる | P1 |
| 13 | publish-pr | 97 | 6496b6d | fetch が失敗しても次の行が流れ、古い `origin/<ブランチ>` に揃える | 機械（fetch-not-chained） |
| 14 | publish-pr | 99 | 6496b6d | 手元に push していないコミットがあっても `merge --ff-only` は通る。公開されていない直しで判定する | P2 |
| 15 | credential-review | 49 | ecdac3b | 候補を外す呼び出し側に publish-pr だけを書き、init-branch を書いていない | P7 |
| 17 | init-branch | 135 | ca9688b | 既存の PR の経路だけ、サブモジュールを初期化しない | P6 |
| 18 | init-branch | 140 | ca9688b | 「3 つ目まで進んでいたら外す」は、3 つ目が失敗したときも外すと読める。同じパスの別の作業ツリーを消す | P3 |
| 19 | publish-pr | 99 | ca9688b | クローンがベースブランチにいると、`merge` がベースブランチを PR の head まで進める | P2 |
| 20 | publish-pr | 100 | ca9688b | 未コミットの変更があっても head の比較は通る。公開されていない直しで判定する | P2 |
| 21 | develop-change | 68 | 2b64a91 | `git status --short` は新しいディレクトリの中のファイルを出さない | 機械（status-short-without-uall） |
| 22 | init-branch | 145 | 2b64a91 | サブモジュールの取得が失敗すると作業ツリーが残り、やり直したときに止まる | P1 |
| 34 | develop-change | 68 | db3b9a8 | `ignore = dirty` のサブモジュールの中の変更は `git status` に出ない | P5 |

拾う手段の内訳: 機械 3、P1 2、P2 6、P3 2、P4 1、P5 1、P6 2、P7 1（計 18）。

## 足し方

`/review-skill` を通した後に、ほかのレビュー（CodeRabbit・Codex・人）がスキルの手順の誤りを見つけ、直したときは、ここに 1 行足す。綴りで拾える形ならルールも足す（`check_rules.json`）。足すのはメインセッションで、オーナーが指示したときに行う。
