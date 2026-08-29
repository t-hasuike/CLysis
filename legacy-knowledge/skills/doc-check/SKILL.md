---
name: doc-check
description: ドキュメント整合性の「診断」スキル。dead-link検出・命名規則違反・README整合性・reports/昇格判定を実行する。ドキュメント整備作業の最後に基本実行。
---

# /doc-check — ドキュメント整合性チェック（診断）

## 役割

**診断（健康診断）**: ドキュメントの整合性を検査し、問題を検出・報告する。修正や振り分けは行わない。

```
/doc-check（診断）-> 問題を検出・昇格すべきか判定
問題があれば下記へ
/doc-organize（実行）-> 実際にファイルを振り分け・変換
```

**`/doc-organize` との棲み分け**:
- `/doc-check` = **判定する**（As-Is即時昇格 / To-Beオーナー判断 / 問題検出）
- `/doc-organize` = **実行する**（判定結果を受けてファイルを振り分け・変換）

診断だけしたい時は `/doc-check` のみ。振り分けまで進める時は `/doc-check` -> `/doc-organize` の順で実行。

### 言葉遣い
ビジネス上の礼節ある明確な報告形式。OK/NGははっきりと、わからないところはわからないと明確に報告する。

## 発動タイミング

- **必須**: ドキュメント整備作業（ファイル追加・rename・統合）の最後に実行
- **推奨**: セッション終了前の最終確認として実行
- **任意**: オーナーが「整合性を確認して」と指示した時

## チェック項目

### 1. Dead-link検出

knowledge/ 配下の全.mdファイル内のMarkdownリンク `[テキスト](パス)` を検査し、リンク先ファイルが実在するか確認する。

**実行方法**: grep ベースの手動確認
```bash
# knowledge/ 配下のリンク抽出（grep、非greedyな抽出に変更）
grep -rohE '\[[^][]*\]\([^()]*\.md(#[^()]*)?\)' knowledge/ | sort | uniq
# 各リンク先が実在するか ls で確認（相対パスの起点はDC-6参照）
```

**相対パスの解決基準**: リンク先パスは、リンクが記載されているファイル自身のディレクトリを起点として解決すること（リポジトリルートを起点に解決すると相対パスの大半が誤って「リンク切れ」判定される）。実行例: `(cd "$(dirname <リンク元ファイル>)" && ls "<抽出したリンク先パス>")`

**対象範囲**:
- knowledge/ 配下の全.mdファイル
- CLAUDE.md（@参照）
- workspace/ 配下
- .claude/skills/ 配下

**対象外**: 外部URL（http/https）、mailto、アンカーのみ（#）

### 2. 命名規則チェック

knowledge/ 配下のファイルが以下の命名規則に従っているか確認する。

| 接頭辞 | 視点 | 対象 |
|--------|------|------|
| `birdseye_` | 鳥の目（Bird's eye view） | 全体俯瞰・鳥瞰図 |
| `fisheye_` | 魚の目（Fish eye view） | 時系列フロー・プロセスの流れ |
| `wormseye_` | 虫の目（Worm's eye view） | 実装詳細・仕様 |
| なし | 対象外 | README.md、テンプレート、索引、ルート一覧、外部参照原典（_reference/配下） |

**チェック方法**: knowledge/system/ および knowledge/domain/ 配下の.mdファイル（除外対象: README.md、ファイル名末尾が `_template.md`、`_reference/`配下、`knowledge/domain/semantic/` 配下の `SEM-XX_*.md`（current-semanticスキルが定義する公式命名規則））に接頭辞が付いているか確認。付いていないファイルがあれば報告。

**実行コマンド**:

```bash
find knowledge/domain/ knowledge/system/ -name "*.md" \
  ! -name "README.md" ! -name "*_template.md" ! -path "*/_reference/*" ! -path "*/semantic/SEM-*" \
  | while read f; do
  basename="$(basename "$f" .md)"
  if [[ ! "$basename" =~ ^(birdseye|fisheye|wormseye)_ ]]; then
    echo "[NAMING VIOLATION] $f"
  fi
done
```

**合格基準**: 出力が空（違反なし）

### 3. README整合性チェック

knowledge/README.md に記載されたファイルパスと、実際のディレクトリ構成を突合する。

- **未記載ファイル**: ディレクトリに存在するがREADME.mdに記載されていないファイル
- **存在しないファイル**: README.mdに記載されているが実際には存在しないファイル

### 4. reports/ 昇格判定

reports/ 配下のファイルについて、昇格状態を確認する。

**昇格判定基準（目的ベース）**:

| 調査目的 | 昇格タイミング | 判断者 |
|---------|--------------|--------|
| 現行仕様調査（As-Is） | 即時昇格（確定した事実はknowledge/に統合） | 実行者 |
| 将来計画・改善提案（To-Be） | オーナーの意思決定後に昇格 | オーナーが判断 |
| 1回限りの調査 | 昇格不要 | - |

**CLAUDE.md/knowledge/README.mdの正本基準（必須、優先）**:
上記の目的ベース区分に加え、CLAUDE.md §3（根拠レベル）・§6、および knowledge/README.md「reports/ ライフサイクルルール」を必ず確認すること。昇格条件は「複数セッションで参照される見込み」＋「根拠レベルの明記」＋「統合先の存在」であり、レベルC以下でもラベル付きなら昇格できる（確定を待つ必要はない）。
- 条件(1): 複数セッションで参照される見込みがあるか
- 条件(2): 知識として確定しているか（推定ではないか）
- 条件(3): 統合先となる特定のknowledge/ファイルが存在するか（存在しない場合は「昇格先未確定」としてオーナーに確認する）

**チェック内容**:
- `> **昇格済み**` マークが付いていない調査レポートを列挙
- 各レポートの内容から「As-Is（即時昇格対象）」か「To-Be（オーナー判断待ち）」かを判定
- 昇格すべきレポートがあれば `/doc-organize` への連携を提案

### 4-b. マーク漏れ検出（突合チェック）

未昇格ファイルに対して以下のヒューリスティックを実行し、「マーク漏れの可能性」を示唆する。
**判定結果はあくまで参考であり、最終判断はメインセッション・オーナーが行う。**

**手順**:
1. 未昇格ファイルのファイル名（拡張子・接頭辞除く）からキーワードを抽出
   - 例: `c19_bulk_delivery_90days_investigation.md` -> `bulk_delivery_90days`
   - 例: `pr37_arrangement_route_draft.md` -> `pr37_arrangement_route`
2. knowledge/ 配下でキーワードをgrep（大文字小文字無視）
3. 結果の解釈（4段階判定テーブル）:

   | ヒット件数 | 判定 | ラベル | アクション |
   |-----------|------|--------|-----------|
   | 5件以上 | 確実に反映 | `[昇格済み候補]` | 昇格マーク付与を推奨 |
   | 3-4件 | 部分反映（強） | `[要確認]` | オーナーに確認し判断を仰ぐ |
   | 1-2件 | 部分反映（弱） | `[参考]` | 情報として記録。即時アクション不要 |
   | 0件 | 未反映 | `[未反映]` | 廃棄判定を推奨 |

**禁止事項**: grepマッチのみで判断するな。各ヒットファイルの内容を1行確認し、キーワードが文脈上「同じ情報の反映」であることを目視で確かめよ。ファイル名の部分一致や無関係な文脈でのヒットを誤カウントしない。

**注意**: キーワードgrepは「コンテンツの一部が存在すること」を検出するが、「情報として完全に統合されていること」とは別。最終判断は人間が行う。

**将来改善（フェーズ2）**: reports/ ファイルにYAML front-matter（`promoted_to:` フィールド）を追加する構造化追跡に移行すれば、突合精度が向上する。

## I/O仕様

### INPUT
| 種別 | 内容 | 必須/任意 |
|------|------|-----------|
| 対象スコープ | knowledge/ / reports/ / all | 任意（デフォルト: all） |

### OUTPUT
| 種別 | 形式 | 出力先 |
|------|------|--------|
| 診断結果レポート | Markdown（4セクション構成） | reports/ + stdout |

### 前提条件
- knowledge/README.md が最新であること

### 後続スキル（パイプライン）

| スキル | 条件 | 命令 |
|--------|------|------|
| `/doc-organize` | 昇格候補が1件以上検出された場合 | 診断結果保存後、オーナーの承認を得てから `/doc-organize` を実行せよ |

> **To-Be（オーナー判断待ち）が多い場合**: オーナーに一覧を提示し、優先度判断を仰いでから実行せよ
>
> **フォールバック**: 前提条件が成立しない場合は報告して指示を待つ

## 出力形式

```
=== /doc-check 実行結果 ===

## 1. Dead-link検出
- 検出数: X件
- [DEAD] ファイル名:行 -> リンク先

## 2. 命名規則チェック
- 違反数: X件
- [NAMING] ファイル名 -> 接頭辞なし

## 3. README整合性
- 未記載: X件
- 不在: X件

## 4. reports/ 昇格判定
- 未昇格（As-Is、即時昇格推奨）: X件
- 未昇格（To-Be、オーナー判断待ち）: X件
- 昇格済み: X件

=== サマリー ===
問題あり: X件（要対応）
問題なし: 整合性チェック完了
```

## 後続アクション

- dead-link検出 -> 該当ファイルのリンクを修正
- 命名規則違反 -> ファイル名をrename + 参照更新
- README未記載 -> README.mdに追記
- 昇格候補あり -> `/doc-organize` を起動するかオーナーに確認

## 関連スキル

- `/doc-organize` — reports/ -> knowledge/ の昇格実行
- `/doc-organize`（既存文書の更新）— knowledge/ の鮮度管理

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

## 関連ファイル

- `DOC_UPDATE_MAP.md` — 更新波及マップ
- `knowledge/README.md` — ドキュメント構成の唯一の正（Single Source of Truth）

---

## バージョン履歴

| 日付 | Version | 変更内容 |
|------|:-------:|---------|
| 2026-08-06 | 1.1 | スキル定義精読診断により6件を反映。DC-1 命名規則チェックが SEM-XX 形式を認識せず実ファイル4件を誤検出していた問題を是正。DC-2 reports/ 昇格判定基準が CLAUDE.md の正本3条件と一致していない問題を是正（統合先ファイル実在条件が欠落）。DC-4、DC-5、DC-6 dead-link 検出の正規表現を非 greedy 版に修正し、アンカー付きリンク・相対パス解決基準を対応。DC-8 自身のコードブロック内の矢印記号を ASCII 表記に是正 |
