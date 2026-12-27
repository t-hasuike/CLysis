# レビュー基準の一覧

`.claude/agents/reference/review/` に置く、レビューと品質の基準の索引。どの基準を、いつ使うかを示す。

アプリケーションコードの PR のレビューの手順と、レビューで探すものの一覧は `/review-code`（`.claude/skills/review-code/`）が正本で、ここには置かない。対象システム固有の確認経路は `CONVENTIONS.md` §9 の表で選ぶ。

| ファイル | 役割 | 使うとき |
| :--- | :--- | :--- |
| `base_checklist.md` | 一般的なチェック項目（10 カテゴリ） | `/review-code` では使わない。レビューで探すものの正本は `.claude/skills/review-code/reference/review_points.md` |
| `skill_quality_checklist.md` | スキルの実行品質の判定（実行前チェックと成果物の事後監査）。スキルファイル自体の基準は `/review-skill` の `reference/skill_file_criteria.md` | スキルの実行前、スキル成果物の監査時 |
| `legacy_document_quality.md` | レガシー調査ドキュメントの品質基準 | 調査文書を作成・監査するとき |
| `technical_debt_definition.md` | 技術的負債と解消容易性の定義（正本） | `/review-code` で技術的負債の変化を評価するとき |
| `distortion_risk_definition.md` | 歪みリスクの分類（根本原因・症状・重大度）と判定の流れの雛形。対象システムの典型例は持たない | `CLAUDE.md` §4 で負債と確定した振る舞い（と、仕様と確定した振る舞いを実現する構造）を分類するとき |
