# it-infra-failure-analysis

ITインフラ（ネットワーク）障害の初動解析を支える OpenHands プラグイン。

![スキル構成図](docs/skill-map.svg)

## 目的

ネットワーク障害の初動解析を、次の3つの柱で支える。

1. 顧客の曖昧な申告を、少数回の質問で必要情報へ変える
2. ログや文書を全文読みせず、必要な部分だけを切り取る
3. 解析結果を、根拠IDと出典付きで再現できる形に保つ

## スキル構成

| 順番 | スキル | 役割 |
|---|---|---|
| 0 | [intake-triage](skills/intake-triage/SKILL.md) | 初回申告を整理し、次に使うスキルを1つに決める |
| 1 | [customer-intake-ux](skills/customer-intake-ux/SKILL.md) | 1回1問・操作手順だけの短い質問文を、誠意と配慮のある文体で作る |
| 2 | [workspace-conventions](skills/workspace-conventions/SKILL.md) | フォルダ、ID、根拠、再開手順の共通ルールを定める |
| 3 | [material-ingestion](skills/material-ingestion/SKILL.md) | 原本を変えずに安全に展開し、台帳へ登録する |
| 4 | [material-profiling](skills/material-profiling/SKILL.md) | 資料の形式、期間、時刻表現を把握する |
| 5 | [context-extraction](skills/context-extraction/SKILL.md) | 必要な行・項目だけを有限件数で切り取る |
| 6 | [log-analysis](skills/log-analysis/SKILL.md) | 集計、対応付け、異常開始点と根拠登録を行う |
| 7 | [tool-development](skills/tool-development/SKILL.md) | 再現可能な解析プログラムとテストを整備する |
| 8 | [clarifying-questions](skills/clarifying-questions/SKILL.md) | 質問の内容、順序、優先度を決める |
| 9 | [timeline-correlation](skills/timeline-correlation/SKILL.md) | 複数のログ・構成変更・申告症状を同じ時間軸に並べ、因果関係の候補を見つける |
| 10 | [knowledge-lookup](skills/knowledge-lookup/SKILL.md) | マニュアル・公開情報・対応履歴を、出典付き・機密を除いた形で調べる |
| 11 | [config-review](skills/config-review/SKILL.md) | 設定とログを照合し、既定値に依存している箇所と変更履歴を洗い出す |
| 12 | [hypothesis-verification](skills/hypothesis-verification/SKILL.md) | 仮説と反証を台帳で管理し、根本原因を判定基準（4点）で判定する |
| 13 | [reporting](skills/reporting/SKILL.md) | 事実・推測・不明を書き分け、危険操作に警告を付けた報告書を作る |

## 使い方

### 1. 初回申告だけの段階

次の4スキルだけを使う。

1. `workspace-conventions`
2. `intake-triage`
3. `customer-intake-ux`
4. `clarifying-questions`

この段階では、原因を推定しない。怒っている顧客にも誠意が伝わる1問ずつの質問で、必要情報を揃える。運用側は、エージェントが作った質問文の確認と承認だけを行う。

#### 障害受付フォームでまとめて受け取る

相手が技術担当者で、初回に多くの情報を出せる場合は、フォーム（8セクション・18項目。ほとんどが自由記述）で一度に受け取る。OpenHandsのチャットには入力欄を並べる機能がないため、次の3通りを用意している。

| 方法 | 手順 |
|---|---|
| チャットの中で記入する | チャットに `/it-infra-failure-analysis:intake` と入力する。記入用のフォームが表示されるので、書き込んでそのまま送る |
| 入力欄のある画面で記入する | [docs/intake-form.html](docs/intake-form.html) をブラウザで開いて記入し、「記入結果を作る」→「コピーする」の順に押して、チャットへ貼り付ける |
| 記入から解析の経過まで、同じ画面で行う | リポジトリの [app/](../../app/README.md) のWebアプリを起動してリンクを開く。記入して送信すると、解析の経過が同じ画面に流れ、質問にもそこで答えられる |

どちらも、送られたフォームを記録して「確認済み」「不明」「資料待ち」に分け、書かれていない項目だけを追加で聞く。入力画面は1ファイルで完結し、記入内容の保存も送信もしない。

フォームの項目は3か所（[項目の正本](skills/intake-triage/assets/intake-form.md)、[コマンド](commands/intake.md)、入力画面）にある。項目を変えたときは、リポジトリのルートで次を実行して、3か所が一致していることを確かめる。

```bash
python3 scripts/check_intake_form.py
```

### 2. 資料が届いた段階

次のスキルを追加で使う。

1. `material-ingestion`
2. `material-profiling`
3. `context-extraction`
4. `log-analysis`
5. `tool-development`

資料を原本ごと保存し、必要な部分だけを切り取って解析する。

### 3. 原因を特定して報告する段階

次のスキルを追加で使う。

1. `timeline-correlation`
2. `knowledge-lookup`
3. `config-review`
4. `hypothesis-verification`
5. `reporting`

事象を時間軸に並べ、マニュアルと設定で裏付けを取り、仮説を判定基準で確かめてから報告書にまとめる。報告書は人が確認してから顧客へ送る。

## フォルダ構成

```
it-infra-failure-analysis/
├── .plugin/
│   └── plugin.json      # プラグインのメタ情報（必須）
├── agents/              # カスタムエージェント定義（1エージェント1ファイル）
│   └── <エージェント名>.md
├── commands/            # スラッシュコマンド（ファイル名がコマンド名になる）
│   └── intake.md        # /it-infra-failure-analysis:intake
├── skills/
│   └── <スキル名>/
│       ├── SKILL.md     # スキル本体。必ず最初に読む
│       ├── assets/      # 顧客へ送る文面や集計依頼の雛形
│       └── references/  # 詳細な手順や判断基準
├── docs/                # 人間向けの補助資料（構成図、社員向けガイド、障害受付フォームの入力画面）
└── README.md
```

## カスタムエージェント

このプラグインは、解析全体を10エージェントで回す。

| # | エージェント | 役割 |
|---:|---|---|
| 1 | [orchestrator-agent](agents/orchestrator-agent.md) | 進行管理、並行制御、委任、正本更新、結果統合 |
| 2 | [material-ingestion-agent](agents/material-ingestion-agent.md) | 原本の安全な取り込みと台帳登録 |
| 3 | [material-profiling-agent](agents/material-profiling-agent.md) | 資料の形式・期間・時刻表現の把握 |
| 4 | [tool-development-agent](agents/tool-development-agent.md) | 解析プログラムとテストの整備 |
| 5 | [log-analysis-agent](agents/log-analysis-agent.md) | 集計、対応付け、異常開始点、根拠登録 |
| 6 | [timeline-organizer](agents/timeline-organizer.md) | 事象を同じ時間軸へ並べ、因果関係の候補を出す |
| 7 | [doc-investigator](agents/doc-investigator.md) | 設定とログの照合、マニュアルでの仕様確認 |
| 8 | [case-researcher](agents/case-researcher.md) | 対応履歴から類似事例を探し、類似点と相違点を整理する |
| 9 | [challenger](agents/challenger.md) | 結論を否定する立場から、見落としと矛盾を調べる |
| 10 | [reporter](agents/reporter.md) | 事実と推測を書き分けた報告書を作る |

### 進行の基本順序

1. `orchestrator-agent`が受付を行う（障害受付フォーム、または1問ずつの質問）
2. `material-ingestion-agent` → `material-profiling-agent`
3. `tool-development-agent`と`log-analysis-agent`（並行）
4. `timeline-organizer`、`doc-investigator`、`case-researcher`（並行）
5. `challenger`の検証
6. `reporter`の報告書

各エージェントの入力・出力・使用スキル・完了条件・失敗時の扱いは、[エージェント詳細](docs/agents.md)にまとめている。  
受付から解析までの5エージェントの並行実行、依存関係、書き込み権限、競合回避の規則は、[エージェント構成と並行実行](docs/agent-orchestration.md)にまとめている。調査・検証・報告の5エージェントの詳細は、各エージェントの定義ファイルにある。

## カスタムエージェントの追加

`agents/` に `<エージェント名>.md` を1つ作る。先頭のフロントマターに `name` と `description` を書き、本文にエージェントへの指示を書く。エージェントは、このプラグインのスキルとフックを使える。

```markdown
---
name: log-analyst
description: 届いたログから異常開始点を特定し、根拠IDを付けて報告するエージェント
---

# ログ解析エージェント

`workspace-conventions` の規則に従い、`context-extraction` と `log-analysis` を使って解析する。
```

`agents/` 内の `.md` はすべてエージェント定義として読み込まれるため、説明用の文書はここに置かない。

## 読み込み方

```python
from openhands.sdk.plugin import Plugin

plugin = Plugin.load("plugins/it-infra-failure-analysis")
```

`plugin.skills` を `AgentContext(skills=...)` に渡すと、エージェントがスキルを使えるようになる。

## 補助資料

- [社員向けガイド](docs/staff-guide.md)
- [顧客へのトーン規則](skills/customer-intake-ux/references/tone.md)
- [質問順序の設計規則](skills/clarifying-questions/references/question-flow.md)
- [機器・経路の推定規則](skills/clarifying-questions/references/device-inference.md)
- [ルーター代表デモの解析観点](skills/log-analysis/references/network-router-demo.md)
- [状態ファイルの雛形](skills/workspace-conventions/references/templates.md)
