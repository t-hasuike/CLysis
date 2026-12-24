# 出力契約 v2.0

`plan` 以外は `output_root/<UTC時刻>-<8桁の乱数>/` に保存する。JSON は UTF-8、JSONL は 1 行 1 オブジェクト。0 件の JSONL は空ファイル。`manifest.json` は確定（`finalize`）のときに最後に書く。マニフェストの無いランは不完全として扱う。作業領域 `_work/`（記録のマスキング済みの写しと状態）は確定時に削除される。

ID はスクリプトが採番する（証拠 `E-0001`、欠損 `G-0001`、照合 `C-0001`）。別のランのレコードを指すときは `ラン ID:ID` と書く。

| ファイル | 内容 |
|---|---|
| `manifest.json` | 仕様版、スキル版、ラン ID、モード、開始・終了 UTC、ラン状態、実効設定とその SHA-256・計算方法、ツールの版、マスキング規則の版、入力ラン。ソースごとに 対象、固定 SHA または観測期間、取得時刻、実行した操作名と件数、上限、要求回数、状態、欠損 ID。認証値とページトークンは含めない |
| `evidence.jsonl` | 根拠のある、コード側（static）と本番側（dynamic）の観測 |
| `gaps.jsonl` | 取得できなかったもの、見ていないもの、区別できないもの |
| `correlations.jsonl` | コード側の証拠と本番側の証拠の照合 |
| `report.md` | 実効範囲、入口とログ、利用量、照合、欠損と影響、次に確認する項目 |

## 証拠（`evidence.jsonl`）

項目: `id`、`source_id`、`kind`、`locator`、`version`、`collected_at_utc`、`observation`（600 字以内の短い事実）、`data`（種別ごとの構造化した値）、`redactions`（適用したマスキング規則と件数）、`origin`（`script` か `claude`）。取得できない値は `null`。

### 種別の一覧

| 種別 | 作る者 | `data` の主な項目 |
|---|---|---|
| `code_version` | スクリプト | 記録の SHA-256。固定したコミット SHA は `locator` と `version` に入る |
| `entrypoint` | Claude | `entry_type`（`http_route` / `cli` / `lambda_handler` / `main` / `rpc` / `other`）。`http_route` は `method` と `path` も必須 |
| `job` | Claude | `name`、分かれば `schedule` |
| `event_subscription` | Claude | `event_source`（sqs、s3、eventbridge など）、分かれば対象名 |
| `log_statement` | Claude | `template`（コード中のログ文字列の型） |
| `log_group_decl` | Claude | `log_group_name` |
| `deploy_ref` | Claude | `target`（デプロイ先や仕組みの名前、または IaC が宣言する関数・キュー・API・ロードバランサーの名前） |
| `log_route` | スクリプト | メソッド、パスの型、件数、状態コードの分布、最初と最後の観測時刻 |
| `log_event` | スクリプト | レベル、サービス、ハンドラ、イベント名、エラー種別、件数 |
| `log_template` | スクリプト | テンプレート、件数（`message_mode: template` のときだけ） |
| `log_shape` | スクリプト | JSON・テキスト・プラットフォームの件数、キー名の頻度、レベルの分布 |
| `invocation_summary` | スクリプト | 実行回数、コールドスタート、タイムアウト、所要時間 |
| `runtime_version` | スクリプト | 観測した版の文字列と、それが出ていた場所（キー名） |
| `usage_metric` | スクリプト | 期間合計、データポイント数、非ゼロの期間数、最初と最後の非ゼロ時刻、時系列 |

### 位置と版

- コード側（`type: code`）: リポジトリ、固定コミット SHA、対象コードのパスと行範囲、記録のパスと行範囲（`record`・`record_lines`）。`code_version` は行範囲を持たない。`version` は固定コミット SHA。
- ログ（`cloudwatch_logs`）: アカウント、リージョン、グループ、最大 3 件のイベント位置（ストリーム、イベント ID、イベント時刻、取り込み時刻）。`version` は観測期間、環境ラベル、観測した稼働バージョン（不明なら `null`）。
- メトリクス（`cloudwatch_metric`）: アカウント、リージョン、名前空間、メトリクス名、ディメンション、統計、粒度。
- 位置そのものに機微な値がある場合（ストリーム名など）はマスキングし、`redactions` に記録する。

## 追記の書式（`lu.py add`）

Claude が追記できるのは次の 3 種類。1 行 1 レコードの JSONL を `<RUN_DIR>/_work/` に書いて `add` に渡す。1 行でも誤りがあれば、そのファイルは 1 件も追記されない。ID・取得時刻・固定 SHA・記録のパスはスクリプトが付けるので書かない。

```json
{"record":"evidence","source_id":"legacy-code","kind":"entrypoint","path":"routes/web.php","lines":[12,12],"record_lines":[40,40],"observation":"POST /orders を OrderController@store に割り当てている","data":{"entry_type":"http_route","method":"POST","path":"/orders","handler":"OrderController@store"}}
{"record":"gap","source_id":"legacy-code","scope":"app/Http/Controllers/OrderController.php","reason":"unverified","impact":"POST /orders がログを出す箇所を記録から拾えない","next_check":"/legacy-decode の次のサイクルで、ログの出力箇所を確かめる"}
{"record":"correlation","status":"candidate","static_refs":[{"id":"E-0031"}],"dynamic_refs":[{"id":"E-0102"}],"keys":[{"type":"route_method","static_value":"POST /orders","dynamic_value":"POST /orders/{n}","normalization":"数値の区間を {n} に置換して比較"}],"rationale":"メソッドとパスの先頭が一致する","uncertainties":["稼働ビルドと固定 SHA の対応は未確認。デプロイ記録で確認する"],"gap_refs":[]}
```

- 証拠: `kind` は上の表の「Claude」の種別だけ。`path` と `lines` は、記録が引用している対象コードのパスと行番号 `[開始, 終了]`。`record_lines` は、その引用が書かれている写し（`_work/records/`）の行番号で、手がかりの節の中の 30 行以内。その範囲に `パス:行` か `パス:開始-終了` の形で同じ引用が無ければ拒否される。
- 欠損: `reason` は次節の語彙から選ぶ。`source_id` はラン全体なら `null`。
- 照合: 参照先が別のランなら `{"run_id":"…","id":"…"}`。条件は [収集手順](collection.md) §5 のとおりで、満たさなければ拒否される（`verified` は版のキーと入口のキーの両方、`candidate` は `uncertainties`、`unmatched` は片側だけ）。

## 欠損（`gaps.jsonl`）

項目: `id`、`source_id`（ラン全体なら `null`）、`scope`、`reason`、`impact`、`next_check`。入力ランから引き継いだものには `propagated_from`（ラン ID と ID）が付く。

| `reason` | 意味 |
|---|---|
| `permission_denied` | 権限・認証で拒否された |
| `unsupported_source` | 未対応のソース種別 |
| `config_invalid` | 設定の誤りで取得していない（認証先アカウントの不一致と、作業ディレクトリの外を指す記録を含む） |
| `dependency_missing` | boto3 が無い |
| `limit_reached` | 上限・200 件の集計上限で打ち切った、または記録が大きすぎる |
| `redaction_excluded` | 秘匿のために記録しなかった |
| `fetch_failed` | 取得に失敗した（やり直しても続いたレート制限を含む） |
| `version_mismatch` | 版・仕様版の相違（記録の節のリポジトリか版が設定と違う場合、入力ランとして使えなかった場合を含む） |
| `unverified` | 取得はできたが区別・確認ができていない |

## 状態

- ソース状態: `complete`（宣言した収集単位を消化）、`empty`（正常に終了して対象 0 件）、`partial`、`failed`、`skipped`。上限に達して残りを否定できなければ `partial`。`partial`・`failed`・`skipped` には欠損が必ず 1 件以上ある。
- ラン状態: `complete`、`partial`、`failed`。証拠が 1 件も無い場合と、`correlate` で照合が 1 件も無い場合は `failed`。有効な収集・照合対象が無い場合（`all` で有効なソースがコード側の記録だけの場合を含む）は、ランを作らずに終了する（終了コード 2）。

## レポート（`report.md`）

`lu.py report` が雛形を作る。見出しは 実効範囲 / 入口とログ / 利用量 / 照合 / 欠損と影響 / 次に確認する項目 の 6 つ。件数の行と表はスクリプトが埋め、`<!-- AUTO:名前 -->` と `<!-- /AUTO:名前 -->` の印で挟む。`<!-- TODO … -->` を本文に置き換える。

- 冒頭に結論を 1〜3 文で書く（何が分かり、何が分からなかったか）。
- 主張には証拠 ID か欠損 ID を付ける。仮説には根拠と確認方法を書く。
- 件数と表を手で書き直さない。印とその間は書き換えない。雛形を作った後に証拠・欠損・照合を足したら、`lu.py report` をもう一度実行する。印の間だけが今の出力に合わせて更新され、本文は変わらない。

## 確定時の検証（`finalize` / `validate`）

次のどれかに当たると確定しない。

1. 必須ファイル・必須項目の欠落、ID の形式違い・重複、未定義の種別・理由・状態。
2. 証拠が、このランに無いソースや固定 SHA と違うコミットを指している。種別と位置の組み合わせが合わない。
3. 照合の参照先が無い、照合ペアに無い組み合わせ、状態ごとの条件を満たさない。
4. 未収集のソースがある。`partial`・`failed`・`skipped` のソースに欠損が無い。
5. `report.md` が無い、見出しが欠けている、TODO が残っている、存在しない ID を引用している、引用されていない欠損・照合がある、件数の行か表が出力と合っていない、件数の行と表の印が無い。
6. 証拠・欠損・照合・レポートに、マスキング規則に当たる値が残っている。構造的な値の欄とマニフェストは検査しない（[マスキング規則](redaction.md)「分かっている限界」）。
7. （確定後）マニフェストの項目・件数・実効設定のハッシュが出力と一致しない、`_work/` が残っている。

`correlate` では、列挙された入力ランのマニフェストと JSONL を検証し、同じ仕様版のランだけを使う。入力ランの欠損は参照付きで引き継ぐ。本番側の証拠は入力ランのものを参照し、`evidence.jsonl` にはコード側の証拠だけが入る。既存ランの変更も遠隔アクセスもしない。
