---
name: current-spec
description: コードベースの調査とService/UseCase/Modelの仕様を体系的に整理する。レガシーコード調査、影響分析、新機能追加時の事前調査に活用。
argument-hint: <Service/UseCase/Model名> [リポジトリ名]
---

# Service仕様サマリー作成スキル

## 概要

指定されたService/UseCase/Modelの仕様を調査し、統一フォーマットで整理する。

## 調査対象

$ARGUMENTS

## 調査手順

**根拠ルール（必読）**: 本スキルの全成果物は `.claude/skills/_shared/evidence_rules.md` の3値ステータス（確認済み / 推測 / 未調査）と根拠書式に従うこと。根拠（ファイルパス:行番号）を提示できない項目を「確認済み」にしてはならない。

1. **コンテキスト確認**: CLAUDE.md を参照し、プロジェクト概要・リポジトリ構成を把握
2. **ドメイン知識の確認**: knowledge/domain/ 配下のドメイン知識ファイルを確認し、調査対象に関連する知識を事前に把握
   - knowledge/domain/ 配下のファイル一覧を確認
   - タスクのキーワードに関連するファイルを読み込み
   - 既知のビジネスルール・制約を把握した上で調査を開始
   
   #### ドメイン用語の事前確認（任意・用語が曖昧な場合）
   
   コード調査前に用語の解釈が曖昧な場合、以下を先行確認すること:
   - `DOMAIN.md`（リポジトリ直下）— ドメイン用語
   - 用語の意味が不明な場合は推測せず、辞書を参照してから調査を開始する
3. **対象ファイル特定**: Serena の find_symbol でファイルパスを特定
4. **シンボル概要取得**: get_symbols_overview でメソッド一覧を取得
5. **依存関係調査**: find_referencing_symbols で呼び出し元・呼び出し先を特定
6. **サバイバル・チェック（生存確認）**: 調査対象が現在もアクティブに使用されているか確認する

   | チェック項目 | 手法 | 判定基準 |
   |------------|------|---------|
   | 呼び出し元の存在 | Serena find_referencing_symbols | 参照元が1件以上あること。0件なら「デッドコード候補」と記録 |
   | 最終コミット日 | `git log -1 --format=%ci [ファイルパス]` | 1年以上未更新なら「低活性」と記録。判定のみで削除提案はしない |
   | ランタイム利用 | ルート定義・cron定義・キュー登録に含まれるか | 静的に呼ばれていなくてもランタイムで使用される場合がある |

   **注意**: デッドコード候補・低活性の判定は事実の記録のみ。削除・リファクタリングの提案は行わない（状態把握フェーズ禁止ルール）。

7. **詳細読み込み**: 重要メソッドのみ find_symbol で本体を読み込み
8. **差分確認**: 複数リポジトリに同名クラスがある場合、差分を確認

## 出力形式

```markdown
# [Service/UseCase名] 仕様サマリー

**ファイルパス**: `app/Services/xxx/xxxService.php`
**リポジトリ**: [対象リポジトリ（複数の場合は各リポジトリ）]
**最終調査日**: YYYY-MM-DD

---

## 1. 役割（責務）

[このService/UseCaseが担う責務を1-2文で説明]

**呼び出し元**:
- [Controller/UseCase名]: [用途]
- [バッチ名]: [用途]

---

## 2. 主要な機能一覧

| メソッド名 | 概要 | 可視性 | 行番号 | 状態 | 根拠 |
|-----------|------|--------|--------|------|------|
| `methodA()` | ... | public | 45-67 | 確認済み | ファイルパス:45-67 |
| `methodB()` | ... | private | 70-85 | 確認済み | ファイルパス:70-85 |

### 主要メソッド詳細

#### methodA()
- **概要**: ...
- **引数**: `$param1` (型), `$param2` (型)
- **戻り値**: 型
- **処理フロー**:
  1. ...
  2. ...

---

> **中間報告**: セクション2（主要な機能一覧）完了時点でメインセッションに進捗を報告し、継続の承認を得てから依存関係調査へ進むこと。

---

## 3. 依存しているクラス/モジュール

### 内部依存（同一リポジトリ）

| 種別 | クラス名 | 用途 | ファイルパス | 状態 | 根拠 |
|------|---------|------|-------------|------|------|
| Model | xxx | ... | app/xxx.php | 確認済み | app/xxx.php:1-50 |
| Enum | xxx | ... | app/Enums/xxx.php | 確認済み | app/Enums/xxx.php:1-30 |

### 外部依存（他リポジトリ・外部サービス）

| 依存先 | 種別 | 操作 | 用途 | 状態 | 根拠 |
|--------|------|------|------|------|------|
| [依存先名] | DB / API / S3 / キュー / メール等 | **読み取り / 書き込み / 両方** | [用途] | 確認済み | [ファイルパス:行番号] |

---

## 4. 特記事項（レガシーコード・技術的負債）

### ハードコード箇所

| 行番号 | 内容 | 影響 | 改善案 |
|--------|------|------|--------|
| 25-30 | カテゴリ配列 | 新カテゴリ追加時に修正必要 | DB/Enumから動的取得 |

### 技術的負債

| 項目 | 詳細 | 優先度 |
|------|------|--------|
| typo | `ClassName` の typo | 中 |
| 重複 | xxxとyyyの処理重複 | 低 |

### リポジトリ間差分

| 項目 | リポジトリA | リポジトリB | 対応方針 |
|------|-----------|---------|---------|
| xxx | あり | なし | そのまま |

---

### リポジトリ横断調査（複数リポジトリにまたがる機能の場合）

単一リポジトリで完結しない機能を調査する場合、以下の追加項目を記録する:

| 項目 | 内容 |
|------|------|
| **Source of Truth** | どのリポジトリの実装が「正」か |
| **同期タイミング** | リポジトリ間のデータ同期はリアルタイムか、バッチか、イベント駆動か |
| **不整合時の挙動** | 同期が遅延・失敗した場合の影響と復旧方法 |
| **データフロー** | リポジトリA → API/DB/Kinesis → リポジトリBの経路 |

---

## ドキュメント乖離

| 既存ドキュメント | 記述内容 | コード上の実際 | 根拠 |
|---|---|---|---|
| （乖離なしの場合は「検出なし」と記載） | | | |

---

## 変更履歴

| 日付 | 内容 |
|------|------|
| YYYY-MM-DD | 初版作成 |
```

## 報告の心得

1. **事実と推測を区別**: 確認済みは「〜である」、未確認は「〜と思われる（要確認）」
2. **コード参照を明記**: `ファイル名:行番号` の形式で記載
3. **簡潔かつ正確**: 冗長な説明は避け、重要な発見は強調

## 調査状態テンプレート

複数の調査対象を並行管理する場合、以下のテンプレートで調査進捗を記録する。

| 対象 | 状態 | 調査日 | 調査者 | 備考 |
|------|------|--------|--------|------|
| [クラス名/機能名] | 済/未/進行中 | YYYY-MM-DD | [担当] | [特記事項] |

**記入例**:

| 対象 | 状態 | 調査日 | 調査者 | 備考 |
|------|------|--------|--------|------|
| ValidationService | 済 | 2026-03-15 | A | ハードコード3箇所発見 |
| PriceCalculationService | 進行中 | 2026-03-16 | B | 依存関係確認中 |
| InvoiceKohyoService | 未 | - | - | Phase 1の高優先度 |

### パスエイリアス一覧（paths.json 自動生成）

<!-- PATH_TABLE_START -->

**ファイルエイリアス**

| エイリアス | パス |
| :--- | :--- |
| `birdseye_system_overview` | `knowledge/system/01_overview/birdseye_system_overview.md` |
| `wormseye_repositories` | `knowledge/system/02_structure/wormseye_repositories.md` |
| `knowledge_readme` | `knowledge/README.md` |
| `claude_md` | `CLAUDE.md` |
| `claude_local_md` | `CLAUDE.local.md` |
| `birdseye_partner_overview` | `knowledge/quality/distortions/scoped/partner/birdseye_partner_overview.md` |
| `birdseye_cross_cutting_risks` | `knowledge/quality/birdseye_cross_cutting_risks.md` |
| `wormseye_contract_attributes_impact_matrix` | `knowledge/domain/pr2_contract/wormseye_contract_attributes_impact_matrix.md` |
| `birdseye_batch_group` | `knowledge/domain/feature_groups/birdseye_batch_group.md` |
| `birdseye_notification_group` | `knowledge/domain/feature_groups/birdseye_notification_group.md` |
| `birdseye_photo_processing_group` | `knowledge/domain/feature_groups/birdseye_photo_processing_group.md` |
| `birdseye_print_dispatch_group` | `knowledge/domain/feature_groups/birdseye_print_dispatch_group.md` |

**ディレクトリエイリアス**

| エイリアス | パス |
| :--- | :--- |
| `knowledge_system` | `knowledge/system/` |
| `knowledge_domain` | `knowledge/domain/` |
| `knowledge_quality` | `knowledge/quality/` |
| `skills_dir` | `.claude/skills/` |
| `agents_dir` | `.claude/agents/` |

<!-- PATH_TABLE_END -->

---

## I/O仕様

### INPUT
| 種別 | 内容 | 必須/任意 | 例 |
|------|------|-----------|-----|
| 対象クラス | Service/UseCase/Model名 | 必須 | `OrderService`, `CreateOrderUseCase` |
| リポジトリ | 対象リポジトリ指定 | 任意 | `backend`, `frontend` |

### OUTPUT
| 種別 | 形式 | 出力先 |
|------|------|--------|
| Service仕様サマリー | 詳細Markdown（メソッド一覧・依存関係・ビジネスルール） | reports/ + stdout（報告） |

### 前提条件
- Serena MCP が起動していること
- 対象ファイルはSerenaのfind_symbolで特定する（事前特定不要）

### 後続スキル（パイプライン）

| スキル | 条件 | 命令 |
|--------|------|------|
| `/change-impact` | 変更を伴うタスクの場合 | 仕様サマリー完成後、オーナーの承認を得てから `/change-impact` を実行せよ |
| `/create-pr --plan` | バグ修正・軽微な変更の場合 | 影響分析が不要と判断した場合、オーナーに提案する |

> **フォールバック**: 前提条件が成立しない場合は報告して指示を待つ

### 品質チェックポイント
- [ ] 実際のコードを確認したか（推測ではなく）
- [ ] publicメソッド全てを網羅したか
- [ ] 依存関係（DI）を明記したか
- [ ] ビジネスルール・バリデーションを抽出したか
- [ ] ファイルパス:行番号を明記したか
- [ ] リポジトリ間の差分を確認したか
- [ ] ハードコード箇所を特定したか
- [ ] （横断調査時）Source of Truth・同期タイミング・不整合時挙動を明記したか

## Effort 設定

大規模な仕様調査（複数 Service の横断調査、10ファイル以上の依存追跡）の場合、`/effort xhigh` を使用することを推奨する。

理由: 依存関係の網羅的追跡・ハルシネーション防止に高い思考力が有効。特に DI バインディング・設定ファイル分岐・リフレクション経由の動的依存の追跡精度が向上する。

通常の小規模調査（単一 Service・5ファイル以下）では `/effort high` で十分。
