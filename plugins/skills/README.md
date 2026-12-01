# 障害解析スキル一覧

![スキル構成図](skill-map.svg)

## 目的

ネットワーク障害の初動解析を、次の4つの柱で支える。

1. 顧客の曖昧な申告を、少数回の質問で必要情報へ変える
2. ログや文書を全文読みせず、必要な部分だけを切り取る
3. 解析結果を、根拠IDと出典付きで再現できる形に保つ
4. 怒っている顧客にも、誠意と配慮が伝わる文体で対応する

## 共通ルールの図

ワークスペース全体の進め方と、必ず守るルールは、次の図にまとめている。

- [共通ルールの図（SVG）](workspace-conventions.svg)
- [共通ルールの画像（PNG）](workspace-conventions.png)

## スキル構成

| 順番 | スキル | 役割 |
|---|---|---|
| 0 | [intake-triage](intake-triage/SKILL.md) | 初回申告を整理し、次に使うスキルを1つに決める |
| 1 | [customer-intake-ux](customer-intake-ux/SKILL.md) | 1回1問・操作手順だけの短い質問文を、誠意と配慮のある文体で作る |
| 2 | [workspace-conventions](workspace-conventions/SKILL.md) | フォルダ、ID、根拠、再開手順の共通ルールを定める |
| 3 | [material-ingestion](material-ingestion/SKILL.md) | 原本を変えずに安全に展開し、台帳へ登録する |
| 4 | [material-profiling](material-profiling/SKILL.md) | 資料の形式、期間、時刻表現を把握する |
| 5 | [context-extraction](context-extraction/SKILL.md) | 必要な行・項目だけを有限件数で切り取る |
| 6 | [log-analysis](log-analysis/SKILL.md) | 集計、対応付け、異常開始点と根拠登録を行う |
| 7 | [tool-development](tool-development/SKILL.md) | 再現可能な解析プログラムとテストを整備する |
| 8 | [clarifying-questions](clarifying-questions/SKILL.md) | 質問の内容、順序、優先度を決める |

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

## ファイル構成の意味

- `SKILL.md`：スキル本体。必ず最初に読む
- `assets/`：顧客へ送る文面や集計依頼の雛形
- `references/`：詳細な手順や判断基準

## 補助資料

- [クイックリファレンス](quick-reference.md)
- [社員向けガイド](staff-guide.md)
- [共通ルールの図](workspace-conventions.svg)
- [顧客へのトーン規則](customer-intake-ux/references/tone.md)
- [質問順序の設計規則](clarifying-questions/references/question-flow.md)
- [機器・経路の推定規則](clarifying-questions/references/device-inference.md)
- [ルーター代表デモの解析観点](log-analysis/references/network-router-demo.md)
- [状態ファイルの雛形](workspace-conventions/references/templates.md)
