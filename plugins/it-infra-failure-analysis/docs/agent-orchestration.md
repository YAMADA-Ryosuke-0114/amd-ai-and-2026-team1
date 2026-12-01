# 17エージェント構成と並行実行

この資料は、`plugins/it-infra-failure-analysis/agents/` の17エージェントが  
**どう並行し、どう競合を避けるか**を定めるものです。

---

## 1. 構成の目的

- **20エージェント以内**に収める
- **1案件を最後まで回せる**ようにする
- **同時並行**で解析を進める
- **書き込み競合**を起こさない
- **質問を止めない**

現在の構成は **17エージェント**です。

---

## 2. 17エージェント一覧

| # | エージェント | 主な役割 | 並行実行 | 主な出力先 |
|---:|---|---|---|---|
| 1 | `orchestrator-agent` | 進行管理、並行制御、正本更新 | 常時 | `case/`、`case/status.md` |
| 2 | `intake-agent` | 初回申告の記録と質問案作成 | 初回並行 | `case/case.md`、`share/questions/` |
| 3 | `question-planner-agent` | 次の1問の選定と重複管理 | 常時並行 | `share/questions/` |
| 4 | `material-ingestion-agent` | 原本の安全な取り込み | 資料受領後 | `materials/manifest.md`、`workspace-data/extracted/` |
| 5 | `material-profiling-agent` | 形式・期間・時刻の把握 | 取り込み後 | `materials/inventory.md` |
| 6 | `context-extraction-agent` | 必要行だけの抽出 | 取り込み後並行 | `work/` |
| 7 | `tool-development-agent` | 解析プログラムの整備 | 解析と並行 | `programs/` |
| 8 | `log-analysis-agent` | 集計・対応付け・根拠登録 | 解析並行 | `case/evidence/`、`work/` |
| 9 | `timeline-correlation-agent` | 時系列整理と因果候補 | 解析並行 | `work/` |
| 10 | `hypothesis-verification-agent` | 仮説の支持・反証・状態管理 | 解析後並行 | `case/hypotheses.md` |
| 11 | `config-review-agent` | 構成・設定・マニュアル照合 | 調査並行 | `work/`、`knowledge/` |
| 12 | `knowledge-lookup-agent` | 仕様調査と出典整理 | 調査並行 | `knowledge/` |
| 13 | `case-history-agent` | 過去事例の比較 | 調査並行 | `knowledge/` |
| 14 | `challenger-agent` | 反証と別の説明の指摘 | 検証並行 | `work/`、`case/evidence/` |
| 15 | `quality-check-agent` | ルール遵守の検査 | 最終並行 | `rule-check.md` |
| 16 | `risk-warning-agent` | 危険操作の検出と警告 | 検証並行 | `work/`、報告書案 |
| 17 | `reporting-agent` | 報告書の作成 | 最終 | `share/report/` |

---

## 3. 並行実行の基本ルール

1. **`orchestrator-agent`だけが`case/`と`case/status.md`を更新する**
2. **他のエージェントは`work/`、`knowledge/`、`case/evidence/`、`programs/`など、自分の担当領域だけへ書く**
3. **同じファイルへ同時に書かない**
4. **出力ファイル名は、エージェント名と目的を含めた一意な名前にする**
5. **`case/evidence/`は追記のみ。既存`E-xxx`を上書きしない**
6. **並行結果の統合は`orchestrator-agent`だけが行う**

---

## 4. 段階ごとの並行パターン

### 4.1 初回申告だけの段階

```text
orchestrator-agent
   ├── intake-agent
   └── question-planner-agent
```

- `intake-agent`：顧客原文の記録と質問案
- `question-planner-agent`：次の1問の選定
- この2つは並行してよい

### 4.2 資料が届いた段階

```text
orchestrator-agent
   ├── material-ingestion-agent
   └── question-planner-agent
```

- `material-ingestion-agent`：原本の取り込み
- `question-planner-agent`：質問の継続
- 取り込みが完了するまで、`material-profiling-agent`は待つ

### 4.3 資料調査の段階

```text
orchestrator-agent
   ├── material-profiling-agent
   ├── context-extraction-agent
   ├── config-review-agent
   ├── case-history-agent
   └── question-planner-agent
```

- これらは並行してよい
- ただし、`material-profiling-agent`が形式を確定する前に、`context-extraction-agent`が対象行を確定しないこと

### 4.4 解析の段階

```text
orchestrator-agent
   ├── log-analysis-agent
   ├── timeline-correlation-agent
   ├── tool-development-agent
   └── question-planner-agent
```

- `log-analysis-agent`と`timeline-correlation-agent`は、同じ入力から並行してよい
- `tool-development-agent`は、`log-analysis-agent`からの依頼を受けて並行してよい
- 出力ファイルは必ず別にする

### 4.5 検証の段階

```text
orchestrator-agent
   ├── hypothesis-verification-agent
   ├── challenger-agent
   ├── risk-warning-agent
   └── knowledge-lookup-agent
```

- これらは並行してよい
- `hypothesis-verification-agent`と`challenger-agent`は、同じ根拠を参照してよいが、**同じ仮説ファイルへ同時に書かない**

### 4.6 最終段階

```text
orchestrator-agent
   ├── quality-check-agent
   └── reporting-agent
```

- `quality-check-agent`が検査中でも、`reporting-agent`は報告書案を作成してよい
- ただし、**検査不合格のまま報告書を確定しない**

---

## 5. 依存関係

| エージェント | 依存するもの | 待つべき条件 |
|---|---|---|
| `intake-agent` | 顧客申告 | なし |
| `question-planner-agent` | `case/case.md`、既存`Q-xxx` | なし |
| `material-ingestion-agent` | `materials/`内の原本 | 原本が存在すること |
| `material-profiling-agent` | `material-ingestion-agent`の完了 | 資料IDと展開物が確定していること |
| `context-extraction-agent` | `material-profiling-agent`の形式把握 | 対象形式と時刻表現が分かっていること |
| `log-analysis-agent` | `context-extraction-agent`の出力 | 抽出条件と対象期間が確定していること |
| `timeline-correlation-agent` | `log-analysis-agent`または抽出済み事象 | 事象の時刻が正規化されていること |
| `hypothesis-verification-agent` | `case/evidence/` | 根拠が1件以上あること |
| `challenger-agent` | `case/hypotheses.md`、`case/evidence/` | 検証対象の仮説が存在すること |
| `config-review-agent` | 構成情報とマニュアル | 対象資料IDが確定していること |
| `knowledge-lookup-agent` | 調査対象の仕様 | 対象製品とバージョンが分かっていること |
| `case-history-agent` | 過去履歴資料 | 過去事例の資料IDが分かっていること |
| `quality-check-agent` | 全エージェントの出力 | 検査対象が一覧化されていること |
| `risk-warning-agent` | 対処案と構成情報 | 対処案が存在すること |
| `reporting-agent` | `case/evidence/`、`case/hypotheses/` | 検証と検査が揃っていること |

---

## 6. 書き込み権限

| パス | 更新してよいエージェント | ルール |
|---|---|---|
| `materials/` | 誰も更新しない | 読み取り専用 |
| `materials/manifest.md` | `material-ingestion-agent`のみ | 台帳のみ更新可 |
| `materials/inventory.md` | `material-profiling-agent`のみ | 台帳のみ更新可 |
| `workspace-data/extracted/` | `material-ingestion-agent`のみ | 展開後は変更しない |
| `workspace-data/normalized/` | `material-ingestion-agent`のみ | 変換後も原本IDを継承 |
| `case/` | `orchestrator-agent`のみ | 正本は一元管理 |
| `case/evidence/` | 全エージェントが追加可 | 追記のみ、上書き禁止 |
| `programs/` | `tool-development-agent`のみ | README登録とテスト必須 |
| `work/` | 全エージェント | 一意なファイル名で並行可 |
| `knowledge/` | `knowledge-lookup-agent`、`case-history-agent` | 出典と取得日時必須 |
| `share/` | `orchestrator-agent`、`reporting-agent` | 利用者向けの内容のみ |
| `scratchpads/` | 各エージェント | 自分のフォルダのみ |

---

## 7. 競合を避けるための運用

1. **出力パスを事前に割り当てる**  
   `orchestrator-agent`が、各エージェントへ書き込み先を指定する。

2. **IDを事前に予約する**  
   `E-xxx`、`Q-xxx`、`M-xxx`は、`orchestrator-agent`が割り当てる。

3. **同じ資料への読み取りは並行してよい**  
   `log-analysis-agent`と`timeline-correlation-agent`は、同じ`M-xxx`を並行して読んでよい。

4. **同じファイルへの書き込みは並行しない**  
   出力ファイル名が同じ場合は、`orchestrator-agent`が片方を待たせる。

5. **結果は必ず「要約＋根拠＋出力パス」で返す**  
   生データを直接渡さない。

6. **矛盾が出たら該当エージェントへ差し戻す**  
   `orchestrator-agent`が、矛盾する2つの根拠IDを添えて再依頼する。

---

## 8. 完了条件

17エージェント構成が正しく回っているとは、次の状態を指す。

1. `orchestrator-agent`が常に次のアクションを1つに決めている
2. `question-planner-agent`が常に次の1問を保持している
3. 並行してよいエージェントが同時に進み、待つべきものが待っている
4. `case/`と`case/status.md`が`orchestrator-agent`だけによって更新されている
5. `case/evidence/`が追記のみで成長している
6. `work/`内の出力ファイルが一意で、再生成可能である
7. 未確認事項がすべて`Q-xxx`として残っている
8. `quality-check-agent`の検査に合格した後にのみ報告書が確定している

---

## 9. 改善の観点

- 並行実行によって待ち時間が減ったか
- 1エージェントあたりの役割が1つに絞れているか
- 出力先の重複がないか
- 質問回数が減ったか
- 根拠IDの付与が一貫しているか
- 未確認事項が放置されていないか
