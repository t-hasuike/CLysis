# flows — 流れの定義

> **今の流れの正本**: 定義に移した流れだけがこのディレクトリにある。まだ移していない流れの正本は `.claude/skills/README.md` の「パイプライン定義」。

- 課題: どのスキルをどの順に流すかがスキルの本文に散らばり、スキルが順番を抱えて役が増え、手順の飛ばしが起きている。
- 対処: 流れ（工程の並び・分岐・往復・終わり）を、スキルの外のこのディレクトリに 1 つの流れにつき 1 つの YAML ファイルで書く。書いた定義は `bin/check_flows.py` で、流す前に機械で検査する。
- 変わること: 定義に移した流れは、`/run-flow <流れの名前>` が定義どおりに流し、順番を変えるときは定義のファイルを直す。スキルの本文から順番の記述を外し、スキルが 1 つの役と受け取るもの・渡すものだけを持つようにするのは、`/run-flow` で実際に流してから流れごとに行う。

## ファイル

| パス | 中身 |
| :--- | :--- |
| `flows/<流れの名前>.yaml`（拡張子は `.yaml` だけ。`flows/` に `.yml` があれば検査の誤りにする） | 流れの定義。1 ファイル 1 流れ。ファイル名（拡張子を除く）と `name` を同じにする |
| `flows/bin/check_flows.py` | 定義の検査 |
| `.claude/skills/run-flow/SKILL.md` | 定義を読んで流すスキル（`/run-flow`） |
| `flows/tests/` | 検査のテスト |

## 定義の形式

```yaml
name: example                # ファイル名と同じ
description: 何をする流れか
use_when: いつ使うか
inputs:                      # 流れが受け取るもの（任意）
  - Issue の番号
max_steps: 20                # 工程を流す回数の上限（往復を含む）
initial_step: survey
steps:
  - name: survey
    run:
      agent: investigator     # skill: <名前> / agent: <名前> / parallel: [...] のどれか 1 つ
    args: Issue の対象の影響範囲を IMPACT_AXES.md の 7 カテゴリで調べる   # agent の工程では頼みごと（必須）
    receives: [Issue の番号]
    passes: [調査の記録]
    max_visits: 3             # write から戻ってくるので往復に入る
    rules:                    # 上から順に見て、最初に当たった条件の next へ進む
      - when: 調査の記録ができた
        next: write
      - when: 調べる対象が無い
        next: ABORT
  - name: write
    run:
      skill: develop-change
    receives: [調査の記録]
    passes: [変更済みのブランチ]
    skippable_when: 調査だけを頼まれたとき   # 実行の前の了承で外してよい条件（任意）
    max_visits: 3
    rules:
      - when: 変更ができた
        next: COMPLETE
      - when: 調査が足りない
        next: survey
      - when: 外した              # 外したときの行き先（skippable_when を書いた工程には要る）
        next: COMPLETE
```

### 流れの欄

| 欄 | 必須 | 中身 |
| :--- | :--- | :--- |
| `name` | 必須 | 流れの名前。英小文字・数字・ハイフン。ファイル名と同じ |
| `description` | 必須 | 何をする流れか |
| `use_when` | 必須 | いつ使うか |
| `inputs` | 任意 | 流れが受け取るものの一覧 |
| `max_steps` | 必須 | 工程を流す回数の上限（1 以上の整数）。超えたら打ち切る |
| `initial_step` | 必須 | 最初の工程の名前 |
| `steps` | 必須 | 工程の一覧（1 件以上） |

### 工程の欄

| 欄 | 必須 | 中身 |
| :--- | :--- | :--- |
| `name` | 必須 | 工程の名前。流れの中で重ならない。`COMPLETE`・`ABORT` は使えない |
| `run` | 必須 | 流すもの。`skill: <名前>`（`.claude/skills/<名前>/SKILL.md`）、`agent: <名前>`（`.claude/agents/<名前>.md`）、`parallel: [<skill>, ...]`（2 つ以上のスキルを並べて流す。エージェントは頼みごとの `args` を渡せないので入れられない）のどれか 1 つ |
| `args` | 任意 | `run` が `skill` ならスキルに渡す引数、`agent` ならエージェントへの頼みごと（どちらも文 1 つ）。`agent` の工程では必須。`parallel` の工程には書けない。引数で動きが変わるスキル（`/publish-pr` の `--findings` など）や、エージェントに頼むことを、工程の名前から推し量らずに流すため |
| `receives` | 任意 | 受け取るもの。前の工程の `passes` か、流れの `inputs` の語で書く（検査はしない）。その工程で流すスキルやエージェントが実際に受け取るものだけを書く。終わりの報告に載せるためだけに、使わない工程を通して運ばない（`/run-flow` は、途中の工程が渡して、後のどの工程も受け取らなかったものを、終わりの報告に載せる。Step 4） |
| `passes` | 任意 | 渡すもの。その工程で流したものが出したものと、流す者がその工程で数えたもの（`legacy-decode` のサイクルの番号など）だけを書く。受け取ったものを、そのまま書き写さない |
| `rules` | 必須 | 次へ進む条件の一覧（1 件以上）。各行は `when`（条件の文）と `next`（工程の名前か、`COMPLETE`＝終わり、`ABORT`＝打ち切り）。上から順に見て、最初に当たった行の `next` へ進む。どれにも当たらなければ打ち切る。どの工程も、どれかの行から `COMPLETE` にたどり着けなければならない（`ABORT` にしか進まない工程は書けない） |
| `skippable_when` | 任意 | 実行の前の了承で外してよい条件。外せるのは実行の前だけで、流している途中では外さない。外した工程は流さずに、`rules` のうち「外した」ことに当たる行の `next` へ進むので、その行を書く（`/run-flow` の Step 3 の 2） |
| `max_visits` | 往復に入る工程は必須 | その工程を流す回数の上限（1 以上の整数） |

途中で止まってオーナーの判断を待つ所の欄は無い。止まるのは、流しているスキルやエージェントが自分の止まる条件に当たったときと、流す前に `skippable_when` の工程を外すか尋ねるときだけ（2026-12-18 オーナー決定）。止まる条件はスキルの本文が持ち、定義には書き写さない。ただし、止まった後に別の工程へ戻すとき（例: `code-change` の develop・findings で方針が変わる → init-branch）は、その止まり方を `when` に書いた行を置く。`/run-flow` は、止まった理由が書かれた行があるときだけ、止めずにその行を当てる（Step 3 の 4。了承待ち・問いかけは止める）。

## 検査

```bash
python3 flows/bin/check_flows.py            # flows/*.yaml をすべて検査
python3 flows/bin/check_flows.py flows/x.yaml
python3 -m unittest discover -s flows/tests # 検査のテスト
```

終了コード: 0 = 誤り無し、1 = 誤りあり（1 件 1 行で `<ファイル>: <誤り>` を出す）、2 = 実行できない（PyYAML が無い・引数のファイルや `flows/` が無い・UTF-8 で読めない）。PyYAML が要る（CLysis の直下で `python3 -m pip install --require-hashes --only-binary :all: -r requirements.txt`）。

| 検査 | 誤りの例 |
| :--- | :--- |
| YAML として読める | 字下げの崩れ |
| 必須の欄がある・知らない欄が無い・型が合う | `rules` が無い、`rule:` の綴り違い、`max_steps: "20"` |
| `name` がファイル名と同じ | `name: foo` を `bar.yaml` に書いた |
| 工程の名前が重ならない | 同じ `name` が 2 つ |
| `run` のスキルとエージェントが実在する | 消したスキルを呼んでいる |
| `initial_step` と各 `next` が実在する工程か `COMPLETE`・`ABORT` | 綴り違いの工程名 |
| すべての工程に `initial_step` からたどり着ける | どこからも呼ばれない工程 |
| すべての工程から `COMPLETE` にたどり着ける | 往復から抜けられない、`ABORT` にしか進まない工程 |
| 往復に入る工程に `max_visits` がある | 上限の無い往復 |
| `args` が文で、`run` が `skill` か `agent` の工程にある。`agent` の工程には `args` がある | `parallel` の工程に `args`、頼みごとの無い `agent` の工程 |
| `parallel` に `agent` が無い | `parallel: [{skill: a}, {agent: b}]` |
