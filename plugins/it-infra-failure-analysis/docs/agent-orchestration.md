# 6エージェント構成と並行実行

この資料は、`plugins/it-infra-failure-analysis/agents/` の6エージェントが  
**どう並行し、どう競合を避けるか**を定めるものです。

---

## 1. 構成の目的

- **少数のエージェント**で解析全体を回す
- **1案件を最後まで通せる**ようにする
- **同時並行**で解析を進める
- **書き込み競合**を起こさない
- **質問を止めない**

現在の構成は **6エージェント**です。

---

## 2. 6エージェント一覧

| # | エージェント | 主な役割 | 並行実行 | 主な出力先 |
|---:|---|---|---|---|
| 1 | `orchestrator-agent` | 進行管理、並行制御、正本更新 | 常時 | `case/`、`case/status.md` |
| 2 | `intake-agent` | 初回申告の記録と質問案作成 | 初回 | `case/case.md`、`share/questions/` |
| 3 | `material-ingestion-agent` | 原本の安全な取り込み | 資料受領後 | `materials/manifest.md`、`workspace-data/extracted/` |
| 4 | `material-profiling-agent` | 形式・期間・時刻の把握 | 取り込み後 | `materials/inventory.md` |
| 5 | `tool-development-agent` | 解析プログラムの整備 | 解析と並行 | `programs/` |
| 6 | `log-analysis-agent` | 集計・対応付け・根拠登録 | 解析並行 | `case/evidence/`、`work/` |

---

## 3. 並行実行の基本ルール

1. **`orchestrator-agent`だけが`case/`と`case/status.md`を更新する**
2. **他のエージェントは`work/`、`programs/`、`materials/`など、自分の担当領域だけへ書く**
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
   └── material-ingestion-agent（資料が既にある場合）
```

- `intake-agent`：顧客原文の記録と質問案
- 資料が既に届いている場合は、`material-ingestion-agent`を並行して使ってよい
- 資料がまだない場合は、`material-ingestion-agent`は待つ

### 4.2 資料が届いた段階

```text
orchestrator-agent
   ├── intake-agent（継続中の場合）
   └── material-ingestion-agent
```

- `material-ingestion-agent`：原本の取り込み
- `intake-agent`がまだ進行中であれば、並行して続けてよい
- 取り込みが完了するまで、`material-profiling-agent`は待つ

### 4.3 資料調査の段階

```text
orchestrator-agent
   └── material-profiling-agent
```

- `material-profiling-agent`：形式・期間・時刻表現の把握

### 4.4 解析の段階

```text
orchestrator-agent
   ├── tool-development-agent
   └── log-analysis-agent
```

- `tool-development-agent`：解析プログラムの整備
- `log-analysis-agent`：集計・対応付け・根拠登録
- 出力ファイルは必ず別にする

---

## 5. 依存関係

| エージェント | 依存するもの | 待つべき条件 |
|---|---|---|
| `intake-agent` | 顧客申告 | なし |
| `material-ingestion-agent` | `materials/`内の原本 | 原本が存在すること |
| `material-profiling-agent` | `material-ingestion-agent`の完了 | 資料IDと展開物が確定していること |
| `tool-development-agent` | 解析要件 | 対象ログの形式が分かっていること |
| `log-analysis-agent` | 抽出済みの対象ログ | 対象資料IDと期間が確定していること |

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
| `share/` | `orchestrator-agent`のみ | 利用者向けの内容のみ |

---

## 7. 競合を避けるための運用

1. **出力パスを事前に割り当てる**  
   `orchestrator-agent`が、各エージェントへ書き込み先を指定する。

2. **IDを事前に予約する**  
   `E-xxx`、`Q-xxx`、`M-xxx`は、`orchestrator-agent`が割り当てる。

3. **同じ資料への読み取りは並行してよい**  
   `tool-development-agent`と`log-analysis-agent`は、同じ`M-xxx`を並行して読んでよい。

4. **同じファイルへの書き込みは並行しない**  
   出力ファイル名が同じ場合は、`orchestrator-agent`が片方を待たせる。

5. **結果は必ず「要約＋根拠＋出力パス」で返す**  
   生データを直接渡さない。

6. **矛盾が出たら該当エージェントへ差し戻す**  
   `orchestrator-agent`が、矛盾する2つの根拠IDを添えて再依頼する。

---

## 8. 完了条件

6エージェント構成が正しく回っているとは、次の状態を指す。

1. `orchestrator-agent`が常に次のアクションを1つに決めている
2. 並行してよいエージェントが同時に進み、待つべきものが待っている
3. `case/`と`case/status.md`が`orchestrator-agent`だけによって更新されている
4. `case/evidence/`が追記のみで成長している
5. `work/`内の出力ファイルが一意で、再生成可能である
6. 未確認事項がすべて`Q-xxx`として残っている

---

## 9. 改善の観点

- 並行実行によって待ち時間が減ったか
- 1エージェントあたりの役割が1つに絞れているか
- 出力先の重複がないか
- 質問回数が減ったか
- 根拠IDの付与が一貫しているか
- 未確認事項が放置されていないか
