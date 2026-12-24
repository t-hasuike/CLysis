# 収集手順 v2.0

この文書は `bin/lu.py` の動作の仕様であり、Claude が拾い出しと照合で従う基準でもある。スクリプトと食い違いを見つけたら、スクリプトの動作を正として欠損に記録する。

## 1. 実行範囲を固定する（`plan` / `init`）

- 設定 JSON は `schema_version=2.0`。ソース ID は一意な英小文字・数字・`_-`。`enabled` が `true` でないソースには接続しない。未対応の型は `unsupported_source`、値に誤りのあるソースは `config_invalid` の欠損として記録し、残りの有効なソースで続行する。
- 例示値（`YOUR-…`、`0` だけの ID）が残っているソースは使わない。
- コード側の記録（`code-record`）: `repository` は厳密な `owner/repo`、`commit_sha` は記録が読んだ版の完全なコミット SHA、`record` は `/legacy-decode` の記録（`.md`）のプロジェクト相対パス。1 つのソースに 1 つのリポジトリと 1 つの記録を書く。
- AWS: 実在するプロファイル名、12 桁のアカウント ID、リージョン、環境ラベル（利用者の指定として記録する）、重複しない完全なロググループ名。グループ一覧の探索や、記録で見つけたグループへの自動アクセスはしない。記録で見つけたグループ名を読みたい場合は、利用者が設定に追記して新規ランで実行する。
- 時刻は固定 UTC（`YYYY-MM-DDTHH:MM:SSZ`）で、開始を含み終了を含まない。上限はすべて正の整数で、要求回数にはページ取得と再試行を含める。上限・対象に誤りがあるソースは取得を始めない。
- 出力は作業ディレクトリ内の `output_root/<UTC時刻>-<8桁の乱数>/` に限る。絶対パス、`..`、シンボリックリンク解決後に作業ディレクトリの外へ出るパスは拒否する。既存ランの参照にも同じ境界を適用する。
- 対象を変えるときは設定を編集して新規ランを作る。同じランで同じソースを取り直さない。

## 2. コード側の記録の受け取り（`record`）

`/legacy-decode` の記録を読み、照合のコード側に使う。対象システムのコードは読まず、遠隔アクセスもしない。

1. 記録が作業ディレクトリの中（シンボリックリンク解決後）にあることを確かめる。外を指していれば読まない。
2. 記録に「本番の記録と照合する手がかり」の節が 1 つだけあり、その節の「対象リポジトリ」が設定の `repository` と同じで、「対象バージョン」に書かれた完全なコミット SHA が設定の `commit_sha` だけであることを確かめる。違えば `version_mismatch` の欠損にし、ソースを `failed` にする。どのリポジトリのどの版の記録か分からないまま照合しないためである。
3. 記録をマスキングした写しを `_work/records/<ソース ID>/record.md` に置く。元の記録は変えない。
4. 版の証拠（`code_version`）を 1 件作る。記録のパスと SHA-256 を残し、後でどの記録を使ったかを引けるようにする。`build_sha` の照合では、これをコード側に使う。

Claude が写しから拾った事実を `add` で追記するとき、スクリプトは、`record_lines` の範囲（手がかりの節の中で、30 行以内）に `path` と `lines` が `パス:行`（範囲なら `パス:開始-終了`）の形で書かれているかを確かめる。確かめるのは引用の位置までである。`observation` と `data` の内容が引用した行と合うかは Claude が守り、引用先の行が対象のコードに実在するかは `/legacy-decode` の側の監査が確かめる。

| 事象 | 扱い |
|---|---|
| 記録が無い、UTF-8 でない | `fetch_failed`。`failed` |
| 記録が 2 MiB を超える | `limit_reached`。`failed` |
| 手がかりの節が無いか 2 つ以上ある、節のリポジトリか版が設定と違う | `version_mismatch`。`failed` |
| 記録が作業ディレクトリの外を指す | `config_invalid`。読まずに `failed` |

## 3. CloudWatch Logs の動的収集（`dynamic`）

事前に用意された Python 3 と boto3 を使う。無ければ `dependency_missing` の欠損として `skipped` にし、実行中にインストールしない。

1. `boto3.Session(profile_name, region_name)` を作り、自動再試行を止め（`total_max_attempts=1`）、設定ファイル由来のカスタムエンドポイントを無視する（`ignore_configured_endpoint_urls=True`）クライアントを使う。
2. STS の `get_caller_identity()` の Account が設定の `account_id` と一致した場合だけ先へ進む。一致しなければ 1 件も読まずに `failed`。
3. グループごとに `filter_log_events(logGroupName, startTime, endTime, limit)` を呼ぶ。`limit` は残りのイベント予算と 10,000 の小さい方。設定があれば `logStreamNamePrefix` と `filterPattern` を加える。マスキング解除（`unmask`）は使わない。
4. `nextToken` があれば続行する。空ページでもトークンがあれば続行し、同じトークンの繰り返し・上限・失敗は欠損にする。
5. API の `endTime` はその時刻を含むので、応答をローカルで「開始以上・終了未満」に絞る。`eventId` で重複を除く。
6. イベントは保存せず、その場で集計する（次項）。件数は 取得・期間外・重複・期間内・採用・秘匿 に分けて記録する。
7. スロットリングと一時障害は残予算内で最大 2 回再試行する。権限エラーはそのグループの欠損にする。正常に消化して 0 件（`empty`）と、打ち切りやエラーで 0 件（`partial` / `failed`）を区別する。0 件の理由（フィルター、保存期間、利用なし）は区別できないので `unverified` の欠損を残す。

### 集計の規則

生のメッセージは出力にもモデルにも渡さない。[マスキング規則](redaction.md) の「ログの取り出し」に従い、次の形だけを証拠にする。

| 種別 | 元になるもの |
|---|---|
| `invocation_summary` | Lambda の START / REPORT 行（JSON 形式の platform イベントを含む）。実行回数、コールドスタート、タイムアウト、所要時間 |
| `log_route` | メソッドとパスを持つ構造化ログ、またはアクセスログ形式のテキスト。パスはテンプレート化し、状態コードの分布を付ける |
| `log_event` | サービス・ハンドラ・イベント名・エラー種別のいずれかを持つ構造化ログ |
| `log_template` | 自由文のテンプレート。`message_mode` が `template` のときだけ、同じテンプレートが 3 回以上出たものに限る |
| `runtime_version` | ログで観測した版の文字列（Lambda の Version、`version`・`build`・`commit` などのキー） |
| `log_shape` | JSON / テキスト / プラットフォームの件数、キー名の頻度、レベルの分布 |

各証拠には、追跡用に最大 3 件のイベント位置（ストリーム、イベント ID、イベント時刻、取り込み時刻）を付ける。1 グループ・1 種別あたり 200 件を超えた分は欠損にする。`runtime_version` だけは件数の多い 20 件までで、超えた分の欠損は作らない。

## 4. CloudWatch メトリクスによる利用量（`dynamic`）

「どれくらい使われているか」は、ログの件数ではなくメトリクスで測る。ログは上限つきの標本なので、件数を利用量として扱わない。

- `get_metric_data` を、設定に列挙したメトリクス（名前空間、メトリクス名、ディメンション、統計、粒度）と期間に対して呼ぶ。アカウントの確認と再試行の扱いは §3 と同じ。
- メトリクスごとに `usage_metric` の証拠を 1 件作る。期間合計（Sum / SampleCount のとき）、データポイント数、非ゼロの期間数、最初と最後の非ゼロ時刻、時系列を記録する。
- データポイント 0 件は「利用ゼロ」と「名前の誤り・メトリクスが存在しない」を区別できないので、`unverified` の欠損を残す。
- イベント駆動の処理は月単位で 0 の期間がある。期間は長め（90 日程度）に取る。
- 必要な権限は `cloudwatch:GetMetricData`。この操作はリソース単位に絞れないため、プロファイルは読み取り専用にする。

代表的な指定: Lambda は `AWS/Lambda` の `Invocations`（`FunctionName`）、API Gateway は `AWS/ApiGateway` の `Count`（`ApiName`）、ALB は `AWS/ApplicationELB` の `RequestCount`（`LoadBalancer`）、SQS は `AWS/SQS` の `NumberOfMessagesSent`（`QueueName`）。

## 5. 入口とログ・利用量を照合する

設定の `correlation_pairs` にあるソースの組だけを扱う。照合キーは次の 8 種類で、正規化の方法を必ず書く。

| 照合キー | コード側（static） | 本番側（dynamic） |
|---|---|---|
| `log_group_name` | IaC の宣言（`log_group_decl`） | 取得したグループ名 |
| `route_method` | `entrypoint`（http_route） | `log_route` |
| `handler_name` | `entrypoint`・`job` | `log_event`・`invocation_summary` |
| `event_name` | `event_subscription` | `log_event` |
| `log_template` | `log_statement` | `log_template` |
| `metric_dimension` | IaC が宣言する関数名・キュー名など（`deploy_ref` の `target`） | `usage_metric` のディメンション |
| `build_sha` | 記録の固定コミット SHA（`code_version`） | `runtime_version` |
| `deploy_record` | デプロイ定義・CI の記録（`deploy_ref`） | `runtime_version` |

- **verified** — 稼働ビルドと固定コミットの対応（`build_sha` か `deploy_record`）と、入口の一致（それ以外のキー）の両方を、独立した証拠で確認できた場合だけ。ログにある版の文字列だけで Git SHA との対応を作らない。
- **candidate** — 属性は一致するが、版や環境の対応に不明点がある場合。名前や時刻だけの一致、一対多の候補には、曖昧さと確認方法を `uncertainties` に書く。
- **conflict** — 根拠に食い違いがある場合。
- **unmatched** — 片側だけの観測。欠落、標本の偏り、リリース差、フィルターを検討して `uncertainties` に書く。ログの未観測から処理の不存在を断定しない。

## 6. ソース種別を追加するとき

スクリプトに収集器を追加し、この文書に 入力の検証、読み取り方式、必要権限、証拠の位置と版、打ち切り条件 を定義する。設定から任意のコマンドや URL を実行する方式は使わない。対象システムのコードを読む収集器は足さない（`/legacy-decode` の役）。候補: ALB アクセスログ（S3 / Athena）、CloudWatch Logs Insights の集計。

公式仕様  
[AWS FilterLogEvents](https://docs.aws.amazon.com/AmazonCloudWatchLogs/latest/APIReference/API_FilterLogEvents.html) · [AWS GetMetricData](https://docs.aws.amazon.com/AmazonCloudWatch/latest/APIReference/API_GetMetricData.html)
