# 5エージェント構成と並行実行

この資料は、`plugins/it-infra-failure-analysis/agents/` の5エージェントが  
**どう並行し、どう競合を避けるか**を定めるものです。

---

## 1. 構成の目的

- **少数のエージェント**で解析全体を回す
- **1案件を最後まで通せる**ようにする
- **同時並行**で解析を進める
- **下位診断スキル**を適切に指示する
- **書き込み競合**を起こさない
- **質問を止めない**

現在の構成は **5エージェント**です。

---

## 2. 5エージェント一覧

| # | エージェント | 主な役割 | 並行実行 | 主な出力先 |
|---:|---|---|---|---|
| 1 | `orchestrator-agent` | 進行管理、並行制御、下位診断スキル指示、正本更新 | 常時 | `case/`、`case/status.md` |
| 2 | `material-ingestion-agent` | 原本の安全な取り込み | 資料受領後 | `materials/manifest.md`、`workspace-data/extracted/` |
| 3 | `material-profiling-agent` | 形式・期間・時刻の把握 | 取り込み後 | `materials/inventory.md` |
| 4 | `tool-development-agent` | 解析プログラムの整備 | 解析と並行 | `programs/` |
| 5 | `log-analysis-agent` | 集計・対応付け・根拠登録 | 解析並行 | `case/evidence/`、`work/` |

初回受付は、`orchestrator-agent`が`intake-triage`、`customer-intake-ux`、`clarifying-questions`を直接使って扱う。

---

## 3. 下位診断スキル

解析後半で、次のスキルを`orchestrator-agent`の指示に従って使う。

| スキル | 使う条件 | 主な指示先 |
|---|---|---|
| `timeline-correlation` | 複数資料の時刻が揃った | `log-analysis-agent` |
| `knowledge-lookup` | マニュアルや過去事例が必要 | `log-analysis-agent`または`orchestrator-agent` |
| `config-review` | 設定とログの整合を確認する | `log-analysis-agent` |
| `hypothesis-verification` | 仮説と反証を管理する | `orchestrator-agent`または`log-analysis-agent` |
| `reporting` | 報告書を作る | `orchestrator-agent` |

---

## 4. 並行実行の基本ルール

1. **`orchestrator-agent`だけが`case/`と`case/status.md`を更新する**
2. **他のエージェントは`work/`、`programs/`、`materials/`など、自分の担当領域だけへ書く**
3. **同じファイルへ同時に書かない**
4. **出力ファイル名は、エージェント名と目的を含めた一意な名前にする**
5. **`case/evidence/`は追記のみ。既存`E-xxx`を上書きしない**
6. **並行結果の統合は`orchestrator-agent`だけが行う**

---

## 5. 段階ごとの並行パターン

### 5.1 初回申告だけの段階

```text
orchestrator-agent
   └── （初回受付スキルを直接使う）
```

- `intake-triage`
- `customer-intake-ux`
- `clarifying-questions`

初回連絡では、次の3つの質問モードから選ぶ。

| モード | 使う条件 | 内容 |
|---|---|---|
| `form` | 必須情報を一度に集めたい | 必須項目を列挙し、最後に「その他」の自由記述欄を置く |
| `single` | 顧客が混乱している、怒っている、ITに不慣れ | 1回に1問だけの短い質問 |
| `open` | 顧客が文章で説明できる | 1つのテーマについて自由に書いてもらう |

`form`を使う場合は、必要最小限の必須項目だけを並べる。  
全く別のテーマの質問を1通に混ぜない。

### 5.2 資料が届いた段階

```text
orchestrator-agent
   └── material-ingestion-agent
```

- `material-ingestion-agent`：原本の取り込み
- 取り込みが完了するまで、`material-profiling-agent`は待つ

### 5.3 資料調査の段階

```text
orchestrator-agent
   └── material-profiling-agent
```

- `material-profiling-agent`：形式・期間・時刻表現の把握

### 5.4 解析の段階

```text
orchestrator-agent
   ├── tool-development-agent
   └── log-analysis-agent
```

- `tool-development-agent`：解析プログラムの整備
- `log-analysis-agent`：集計・対応付け・根拠登録
- 出力ファイルは必ず別にする

### 5.5 下位診断の段階

```text
orchestrator-agent
   ├── timeline-correlation
   ├── knowledge-lookup
   └── config-review
```

- これらは、`orchestrator-agent`の指示に従って並行して使える
- `hypothesis-verification`は、これらの結果が揃ってから使う

### 5.6 最終段階

```text
orchestrator-agent
   ├── hypothesis-verification
   └── reporting
```

- `hypothesis-verification`：仮説と反証の確定
- `reporting`：報告書案の作成
- 両方を同時に開始してよいが、**報告書の確定は仮説検証の後**に行う

---

## 6. 依存関係

| エージェント / スキル | 依存するもの | 待つべき条件 |
|---|---|---|
| `material-ingestion-agent` | `materials/`内の原本 | 原本が存在すること |
| `material-profiling-agent` | `material-ingestion-agent`の完了 | 資料IDと展開物が確定していること |
| `tool-development-agent` | 解析要件 | 対象ログの形式が分かっていること |
| `log-analysis-agent` | 抽出済みの対象ログ | 対象資料IDと期間が確定していること |
| `timeline-correlation` | 複数資料の時刻 | 各資料の時刻表現が把握されていること |
| `knowledge-lookup` | 調査対象の仕様 | 対象製品とバージョンが分かっていること |
| `config-review` | 構成情報とログ | 対象設定とログが揃っていること |
| `hypothesis-verification` | 根拠と反証 | `case/evidence/`が1件以上あること |
| `reporting` | 検証済みの結果 | `hypothesis-verification`が終わっていること |

---

## 7. 書き込み権限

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

## 8. 競合を避けるための運用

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

## 9. 完了条件

5エージェント構成が正しく回っているとは、次の状態を指す。

1. `orchestrator-agent`が常に次のアクションを1つに決めている
2. 下位診断スキルの使いどころが指示されている
3. 並行してよいエージェントとスキルが同時に進み、待つべきものが待っている
4. `case/`と`case/status.md`が`orchestrator-agent`だけによって更新されている
5. `case/evidence/`が追記のみで成長している
6. `work/`内の出力ファイルが一意で、再生成可能である
7. 未確認事項がすべて`Q-xxx`として残っている

---

## 10. 改善の観点

- 並行実行によって待ち時間が減ったか
- 下位診断スキルの指示が明確か
- 1エージェントあたりの役割が1つに絞れているか
- 出力先の重複がないか
- 質問回数が減ったか
- 根拠IDの付与が一貫しているか
- 未確認事項が放置されていないか

---

## 11. 調査・検証・報告の5エージェント

受付から解析までの5エージェントに加えて、次の5エージェントがある。統括エージェントは、下位診断をこれらへ委任する。

| エージェント | 委任する条件 | 主な出力先 |
|---|---|---|
| `timeline-organizer` | 複数資料の時刻が揃った | `work/`（時系列の案） |
| `doc-investigator` | 設定とログの整合、仕様の確認が必要 | `case/evidence/`、`knowledge/` |
| `case-researcher` | 過去の類似事例を調べたい | `knowledge/` |
| `challenger` | 結論の案ができた | `scratchpads/challenger/`、`case/evidence/` |
| `reporter` | 検証が済み、報告書を作る | `share/report/` |

`timeline-organizer`、`doc-investigator`、`case-researcher`は並行してよい。`challenger`の指摘が残っているまま、`reporter`の報告書を確定しない。

品質管理（検査）を担当するエージェントが追加された場合は、報告を確定する前に検査を依頼する。

## 12. 実行時の注意：スキルの置き場所

OpenHands SDK 1.65.0で実際に動かして確認した内容。

- エージェント定義の先頭（フロントマター）に `skills:` を書くと、OpenHandsはそのスキルを**作業フォルダの `.agents/skills/`**、または利用者の `~/.agents/skills/` から探す。プラグインの `skills/` は探さない。
- 見つからない場合、そのエージェントは登録されず、読み飛ばされる（「Skill 'workspace-conventions' not found but was given to agent」という警告が出る）。エラーで止まらないため、気づきにくい。
- 現在、`skills:` を持つのは上の5エージェント。プラグインを読み込んだだけの状態では、この5件が読み飛ばされ、登録されるのは残りの5件だけになる。
- 対処：作業フォルダの `.agents/skills/` へ、プラグインの `skills/` をコピーしておく。こうすると10エージェントすべてが登録される。`app/` のWebアプリは、案件ごとの作業フォルダを作るときに、このコピーを自動で行う。

登録されたエージェントは、次のように確かめられる。

```python
from openhands.sdk.subagent.registry import get_registered_agent_definitions

print(sorted(d.name for d in get_registered_agent_definitions()))
```
