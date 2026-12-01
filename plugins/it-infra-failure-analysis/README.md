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

## 使い方

### 1. 初回申告だけの段階

次の4スキルだけを使う。

1. `workspace-conventions`
2. `intake-triage`
3. `customer-intake-ux`
4. `clarifying-questions`

この段階では、原因を推定しない。怒っている顧客にも誠意が伝わる1問ずつの質問で、必要情報を揃える。運用側は、エージェントが作った質問文の確認と承認だけを行う。

### 2. 資料が届いた段階

次のスキルを追加で使う。

1. `material-ingestion`
2. `material-profiling`
3. `context-extraction`
4. `log-analysis`
5. `tool-development`

資料を原本ごと保存し、必要な部分だけを切り取って解析する。

## フォルダ構成

```
it-infra-failure-analysis/
├── .plugin/
│   └── plugin.json      # プラグインのメタ情報（必須）
├── agents/              # カスタムエージェント定義（1エージェント1ファイル）
│   └── <エージェント名>.md
├── skills/
│   └── <スキル名>/
│       ├── SKILL.md     # スキル本体。必ず最初に読む
│       ├── assets/      # 顧客へ送る文面や集計依頼の雛形
│       └── references/  # 詳細な手順や判断基準
├── docs/                # 人間向けの補助資料（構成図、社員向けガイド）
└── README.md
```

## カスタムエージェント

このプラグインは、解析全体を17エージェントで回す。

| # | エージェント | 役割 |
|---:|---|---|
| 1 | [orchestrator-agent](agents/orchestrator-agent.md) | 進行管理、並行制御、正本更新、結果統合 |
| 2 | [intake-agent](agents/intake-agent.md) | 初回申告の記録と顧客向け質問案の作成 |
| 3 | [question-planner-agent](agents/question-planner-agent.md) | 次に聞く1問の選定と重複管理 |
| 4 | [material-ingestion-agent](agents/material-ingestion-agent.md) | 原本の安全な取り込みと台帳登録 |
| 5 | [material-profiling-agent](agents/material-profiling-agent.md) | 資料の形式・期間・時刻表現の把握 |
| 6 | [context-extraction-agent](agents/context-extraction-agent.md) | 必要な行だけの有限件数抽出 |
| 7 | [tool-development-agent](agents/tool-development-agent.md) | 解析プログラムとテストの整備 |
| 8 | [log-analysis-agent](agents/log-analysis-agent.md) | 集計、対応付け、異常開始点、根拠登録 |
| 9 | [timeline-correlation-agent](agents/timeline-correlation-agent.md) | 時系列整理と因果候補の抽出 |
| 10 | [hypothesis-verification-agent](agents/hypothesis-verification-agent.md) | 仮説の支持・反証・状態管理 |
| 11 | [config-review-agent](agents/config-review-agent.md) | 構成・設定・マニュアルの照合 |
| 12 | [knowledge-lookup-agent](agents/knowledge-lookup-agent.md) | 仕様調査と出典整理 |
| 13 | [case-history-agent](agents/case-history-agent.md) | 過去事例の類似点・相違点の整理 |
| 14 | [challenger-agent](agents/challenger-agent.md) | 反証、別の説明、矛盾の指摘 |
| 15 | [quality-check-agent](agents/quality-check-agent.md) | ルール遵守と形式の検査 |
| 16 | [risk-warning-agent](agents/risk-warning-agent.md) | 危険操作の検出と承認条件の明示 |
| 17 | [reporting-agent](agents/reporting-agent.md) | 報告書の作成 |

### 進行の基本順序

1. `orchestrator-agent`
2. `intake-agent`
3. `question-planner-agent`
4. `material-ingestion-agent`
5. `material-profiling-agent`
6. `context-extraction-agent`
7. `tool-development-agent`
8. `log-analysis-agent`
9. `timeline-correlation-agent`
10. `hypothesis-verification-agent`
11. `config-review-agent`
12. `knowledge-lookup-agent`
13. `case-history-agent`
14. `challenger-agent`
15. `quality-check-agent`
16. `risk-warning-agent`
17. `reporting-agent`

各エージェントの入力・出力・使用スキル・完了条件・失敗時の扱いは、[エージェント詳細](docs/agents.md)にまとめている。  
17エージェントの並行実行、依存関係、書き込み権限、競合回避の規則は、[17エージェント構成と並行実行](docs/agent-orchestration.md)にまとめている。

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
