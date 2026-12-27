# スキル一覧・パイプライン定義

## スキル一覧

| # | スキル | 概要 | INPUT | OUTPUT |
|----|--------|------|-------|--------|
| 1 | `/context-inject` | 着手前の既存情報確認・欠落防止（knowledge/・reports/・memory） | タスク概要 | 既存情報の列挙 |
| 3- | `/legacy-survey` | レガシーのリポジトリ全体の土台づくり（初回と変更時の差分）。保存先には書かず、下書きを出す | 対象リポジトリ | 土台の下書き（`reports/`）・オーナーへの質問 |
| 3 | `/legacy-decode` | レガシーの解明。逆生成仕様書（対象システムの評価はしない）。土台は `/legacy-survey` | Phase指定・対象機能 | 逆生成仕様書と3つの地図に足す事実の下書き（`reports/`。保存先へは `/doc-organize --promote <足す下書き> --whole <無い文書の下書き>...`） |
| 3+ | `/legacy-evaluation` | `/legacy-decode` の記録を読み、サービスの仕様不備（利用者・社内で運用する人・外部の取引先から見た振る舞いの欠けと食い違い）の候補を洗い出す。対象システムのコードは読まない | `/legacy-decode` の分析レポートまたは逆生成仕様書（Phase 3 を通ったもの）。分類には、意図を読み取れる文書とオーナーの回答も使う | 仕様不備の候補の一覧（仕様・不備・未判定の分類、オーナーへの質問） |
| 3++ | `/legacy-difficulty` | `/legacy-evaluation` の不備・未判定の候補 1 件ごとに、直す難しさを 4 つの軸（触る箇所・巻き込むデータ・巻き込む相手・確かめにくさ）で数え、小・中・大にまとめる。記録と対象システムのコード（版を固定）を読む | `/legacy-evaluation` の報告書・その入力の `/legacy-decode` の記録・対象コード | 候補ごとの難しさ（段階・決め手・軸ごとの数と数えた手段） |
| 4 | `/current-distortion` | 対象領域の記録を通して読み、それぞれの目的では正しい処理が、通して見ると食い違う箇所（歪み）を見つける。関わる箇所だけコードで確かめ、仕様か未判定かを分ける。原因の分類・重大度・直し方・順番は書かない | 対象領域・記録（`/legacy-decode` の記録、知識の保存先の地図とドメインの文書）・対象リポジトリ | 矛盾の報告書（A と B の目的と動き・起きる条件・誰に何が起きるか・どこまで届くか・仕様 / 未判定とオーナーへの質問） |
| 5 | `/current-semantic` | 業務ドメインのセマンティックモデル・用語定義作成 | ドメイン名・主要テーブル名 | SEM-XX セマンティックモデルの下書き（`reports/`。保存先へは `/doc-organize --promote --whole`） |
| 8 | `/init-branch` | 対象を実測し、方針・約束・リスク分析を Issue のコメントに書いて了承を得てから、作業ブランチを作る | Issue 番号・リポジトリ名・[ベースブランチ]・[影響範囲の報告]・[変わる点と今の作業ブランチ（方針を書き直すとき）] | 方針のコメントの URL・作業ブランチ |
| 8+ | `/develop-change` | 実装者を決めて実装し、約束の検証の方法で確かめる | Issue 番号・[リポジトリのパス] | 未コミットの変更・検証の結果・実装者 |
| 8++ | `/publish-pr` | コミット・push 前の確認・push・PR 作成。指摘対応の公開（push・PR 本文の直し・PR へのコメント） | 作業ツリーかクローンのパス・Issue 番号・[ベースブランチ]、または --findings PR 番号・リポジトリパス・/triage-findings の一覧 | PR URL・PR のコメント・[確かめていない指摘の件数と ID] |
| 8+++ | `/triage-findings` | PR の指摘を 3 つの経路とレビューの記録から全部取り、1 件ずつ今のファイルに当てて振り分ける（ファイル・PR は変えない） | PR 番号・リポジトリパス・[レビューの記録]・[確かめていない指摘の件数と ID] | 振り分けた一覧・経路ごとの件数・[変わる点] |
| 8++++ | `/credential-review` | push と投稿の前に、push 対象の全コミットの追加行（または PR 本文案・PR のコメントの本文案・Issue に投稿する方針の下書き）の認証情報の実値を候補として列挙（publish-pr の Step 2・Step 4・Step 7、init-branch の Step 6、doc-organize の共通 3 から呼ぶ） | リポジトリパス・ベースブランチ、または --body 本文案のパス | 候補一覧（0 件なら 1 行） |
| 9 | `/review-code` | PRレビュー（目的・成果、欠陥、非機能品質、技術的負債、解消容易性を評価する）。実行者は code-reviewer | PR番号・リポジトリ | レビュー報告書（判定と、オーナーに求める判断） |
| 9+ | `/process-review` | PR が変えた要素を、変更ファイルの外と下流リポジトリで探し、意味・振る舞い・構造のいずれが変わるかを判定する。使い始めた要素が上流の本番ブランチに届いているかも見る。網羅レビューは `/review-code` | PR番号・リポジトリ（owner/repo） | 工程またぎレビューの結果（そのまま出力する。報告書のファイルは作らない） |
| 10 | `/review-datamodel` | 論理データモデルの設計審査 | モデル定義ファイル・[--diff] | 設計審査レポート |
| 11 | `/doc-check` | 保存先の決まりに照らした文書の診断 | 対象スコープ | 違反の一覧（リンク・ファイル名・索引・冒頭の欄・昇格の前提） |
| 12 | `/doc-organize` | 保存先の文書の整理（昇格・移動・改名・更新） | --promote [<統合>...] [--whole <丸ごと置く>...] / --move / --update | 保存先への PR と実行の記録（保存先が設定されていなければ、手元の `knowledge/` への書き込みと実行の記録） |
| 13 | `/kpt` | ふりかえり（Keep/Problem/Try） | マイルストーン区切り | KPT レポート |
| 16 | `/legacy-usage` | レガシーシステムが本番で実際に使われているかを確かめる。CloudWatch のログと利用量を読み取り専用で集め、`/legacy-decode` が作ったコード側の記録と照合する。コードは読まない（コードを読んで動きを解明するのは `/legacy-decode`） | モード（plan / dynamic / correlate / all）・設定ファイル。照合には `/legacy-decode` の記録（Phase 3 を通ったもの） | 新規ラン（`evidence.jsonl`・`gaps.jsonl`・`correlations.jsonl`・`report.md`・`manifest.json`） |
| 17 | `/verification-items` | PR やリリースを取り込む前に、dev・stg・本番で何を確かめたら取り込んでよいかの検証項目を作る。変更の全件（デプロイの差分を含む）と項目を対応させ、`.claude/skills/verification-items/reference/verification_items_template.md` の形で書く | `OWNER/REPO#N`・[種類]・[段階] | 検証項目の下書き（投稿はオーナーの指示） |
| 18 | `/review-skill` | CLysis のスキル（`.claude/skills/**`）を、実行者が書かれたとおりに流したときの誤り（失敗で次へ進む・前提の状態が崩れる・片付けが他のものを消す など）の候補を挙げる。`/run-flow code-change` でスキルを変えた PR と、オーナーが指示したときに流す。実行者は doc-reviewer | PR 番号、またはスキルのパス | 監査記録（機械の検査の結果・候補・F01〜F09 の判定） |
| 19 | `/run-flow` | `flows/` の流れの定義（`flows/<名前>.yaml`）を読み、書かれた順にスキルとエージェントを流す。止まるのは、流しているスキルが自分の止まる条件に当たったときと、流す前に外してよい工程を尋ねるときだけ | 流れの名前・定義の `inputs`、または `--resume` 実行の記録 | 終わり方（完了・打ち切り・止まった）と、最後の工程が渡したもの・途中の工程が渡して後のどの工程も受け取らなかったもの、実行の記録（`workspace/in_progress/`。完了・打ち切りで終えたら `workspace/archive/` に移す。止まったときは移さない） |

エージェント（`.claude/agents/`）: code-reviewer（アプリケーションコードと対応案が効くかの独立レビュー）、doc-reviewer（文書として正しいかの独立レビュー）、investigator（読み取り専用の調査。変更の影響範囲の調査も受け持つ）。汎用の探索は built-in の Explore、並列作業は general-purpose を使う。

---

## スキル分類

### 着手前
- `/context-inject` — 既存の調査結果・分析結果を引く

### As-Is系（現状理解）
- `/legacy-survey` — レガシーのリポジトリ全体の土台づくり（自動収集・定量スキャン・質問の生成）
- `/legacy-decode` — レガシーの解明（掘削・品質ゲート・仕様書逆生成）
- `/legacy-evaluation` — 解明の記録から、サービスの仕様不備の候補を洗い出す
- `/legacy-difficulty` — 仕様不備の候補を直す難しさを、4 つの軸で数えて小・中・大にまとめる
- `/legacy-usage` — 本番で使われているかの確認（ログと利用量の収集、`/legacy-decode` の記録との照合）
- `/current-distortion` — 通して見たときの矛盾（歪み）を見つける
- `/current-semantic` — ドメインの意味の整理

### 実行系
- `/run-flow` — `flows/` の流れの定義を順に流す（定義に移した流れの入口）
- `/init-branch` — 方針の了承と作業ブランチの作成
- `/develop-change` — 実装と検証
- `/publish-pr` — PR の作成と、指摘対応の公開
- `/triage-findings` — PR の指摘を取って振り分ける（指摘対応の入口）
- `/credential-review` — push・PR 本文・指摘対応の PR のコメント・Issue の方針のコメント・doc-organize の push（保存先と CLysis 側）と PR 本文の前の認証情報の実値の検査
- `/review-code` — PR品質レビュー
- `/process-review` — PR の変更が、変更ファイルの外と下流・上流のリポジトリに及ぼす影響の確認
- `/review-datamodel` — 論理データモデル設計審査
- `/review-skill` — スキルの手順の誤りの候補（`/run-flow code-change` の工程か、オーナーの指示で、doc-reviewer が実行）
- `/verification-items` — 取り込む前の検証項目（dev・stg・本番）の作成

### ドキュメント系
- `/doc-check` — 保存先の決まりに照らした文書の診断
- `/doc-organize` — 保存先の文書の整理（昇格・移動・改名・更新を PR で）

### 運用系
- `/kpt` — ふりかえり

---

## パイプライン定義

### 1. 影響調査フロー（新機能追加・仕様変更）

```
/context-inject [タスク概要]
  ↓ （既存の調査・分析を列挙）
investigator に委任 [変更内容]
  ↓ （IMPACT_AXES.md の7カテゴリで影響範囲を調べる）
影響範囲の報告
```

**トリガー**: 新機能追加、仕様変更、DBスキーマ変更
**最終成果物**: investigator の影響範囲の報告（出力先のファイルを依頼で指定すればそこへ、指定しなければ結果のテキストで返る。`.claude/agents/investigator.md` の「報告」）

---

### 2. バグ調査フロー

```
/context-inject バグ調査
  ↓
investigator に委任 [関連のクラス・機能]
  ↓ （コード追跡で根本原因を特定）
リスク・修正方針を記録（investigator は読み取り専用なので、メインセッションが reports/ へ）
```

---

### 3. レガシー解明フロー

定義に移した。工程・分岐・往復の正本は定義のファイルで、ここには書かない。

- 土台づくり（`flows/legacy-survey.yaml`）: 流すのは `/run-flow legacy-survey`
- 1 つの機能の解明（`flows/legacy-decode.yaml`）: 流すのは `/run-flow legacy-decode`

2 本に分けているのは、土台づくりの最後が保存先への PR（1 本）で、それをオーナーがマージしてから解明を流すため（解明は土台を保存先から読む）。どちらの流れも、最後に `/doc-organize` で下書きを保存先への PR にする。

定義に入れなかった続き（したいときに、人が呼ぶ）:

```
/legacy-evaluation [分析レポートまたは逆生成仕様書]（仕様の穴を洗い出したいとき。Phase 3 を通った後ならいつでも。サービスの仕様不備の候補・オーナーへの質問）
  ↓ （候補を直す難しさを見比べたいとき）
/legacy-difficulty [/legacy-evaluation の報告書]（候補ごとの難しさ: 小・中・大と決め手）

/legacy-usage correlate または all [設定ファイル]（本番で使われているかを確かめたいとき。Phase 3 を通った後ならいつでも。手がかりの節を埋めた記録を渡す）
```

**特徴**: 1 機能・1 リポジトリを 1 回の解明で深掘りし、解明を重ねて地図を育てる。Phase 4 の地図の下書きは省略しない

---

### 4. 歪み分析フロー

```
/context-inject [対象領域]（既存の記録を引く）
  ↓ （渡す側と受け取る側の両方の動きが書かれた記録が無いとき）
/legacy-decode Phase 0〜3 [足りない処理]（記録を作る。流し方は「3. レガシー解明フロー」）
  ↓
/current-distortion [対象領域] [記録]（矛盾の報告書・オーナーへの質問）
  ↓ （スキルの Step 6）
doc-reviewer の監査
  ↓
オーナーの判断（質問への回答、直すかどうかと順番。直すなら Issue を起票して /init-branch）
```

**トリガー**: 工程・機能・リポジトリをまたぐ不整合を疑うとき。`/legacy-evaluation` が対象機能の外にまたがる候補を回したとき。`/review-code` が影響範囲を超えて複数の箇所が食い違う問題を見つけたとき

---

### 5. PRレビューフロー

```
/review-code [PR番号] [リポジトリ]（code-reviewer に委任）
  ↓ （対象を固定 → 見る基準 → 変更を理解し目的を推定 → 探すものを当てる → 目的の情報源・作者の説明と突き合わせ → 対応要求・問いかけ・判定 → 記録）
レビュー報告書（修正必須/判定保留/リリース保留/条件付き承認/承認）
```

**位置づけ**: `/publish-pr` の後工程。GitHub への approve・マージはオーナー

---

### 6. 修正・実装フロー

定義に移した（`flows/code-change.yaml`）。流すのは `/run-flow code-change`。工程・分岐・往復の正本は定義のファイルで、ここには書かない。

**根幹思想**: 「AIが提示 → 人間が確認」の2段階承認（方針の了承は `/init-branch` の Step 6、マージはオーナー）

---

### 7. ドキュメント整備フロー

```
reports/ にレポート出力
  ↓
/doc-check [--scope 保存先の相対パス]（保存先の決まりに照らした診断）
  ↓
/doc-organize --promote [<統合する reports のファイル>...] [--whole <丸ごと置く reports のファイル>...] | --move <旧> <新> | --update <パス>（保存先への PR。オーナーは PR のレビューで判断）
  ↓
/doc-check（更新後の再診断）
```

---

## パイプライン実行ルール

1. **チェーニング**: 前のスキルの出力を次の入力に使う（`/legacy-decode` の逆生成仕様書 → investigator の影響範囲の調査の前提、investigator の影響範囲の報告 → `/init-branch` の入力）
2. **中間成果物**: 複数セッションをまたぐ状態は `workspace/in_progress/` に記録する
3. **最終成果物**: `reports/` に 1 つのレポートにまとめ、複数セッションで参照する知識は `knowledge/` へ昇格する（CLAUDE.md §3・§5）
4. **品質ゲート**: 実装前は investigator による影響範囲の調査、実装後は変更の種類で `/review-code`（code-reviewer）か doc-reviewer（CLAUDE.md §8）、knowledge/ の文書は `/doc-check` → `/doc-organize` の順
