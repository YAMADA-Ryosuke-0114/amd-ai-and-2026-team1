# エージェント詳細

この資料は、`plugins/it-infra-failure-analysis/agents/` にある5エージェントの  
目的、入力、出力、使用スキル、完了条件、失敗時の扱い、評価観点をまとめたものです。

---

## 全体像

```text
顧客申告
   │
   ▼
orchestrator-agent
   │
   ├── material-ingestion-agent
   │
   ├── material-profiling-agent
   │
   ├── tool-development-agent
   │
   └── log-analysis-agent
```

初回受付は、`orchestrator-agent`が`intake-triage`、`customer-intake-ux`、`clarifying-questions`を直接使って扱う。

---

## 1. orchestrator-agent

### 目的
解析全体の進行を管理し、各専門エージェントへ作業を委任する。  
下位診断スキルの使いどころも、このエージェントが判断して指示する。

### 入力
- 顧客の初回申告
- `case/case.md`
- `case/status.md`
- 未回答の`share/questions/Q-xxx.md`
- 各エージェントからの返却結果

### 出力
- 次に使うエージェントの指定
- `case/status.md`の更新案
- 各エージェント結果の統合要約
- 未確認事項のリスト
- 下位診断スキルの実行指示
- 質問モードの選択結果

### 使用スキル
- `workspace-conventions`
- `intake-triage`
- `customer-intake-ux`
- `clarifying-questions`
- `context-extraction`
- `timeline-correlation`
- `knowledge-lookup`
- `config-review`
- `hypothesis-verification`
- `reporting`

### 完了条件
- 現在のフェーズが明確になっている
- 次のアクションが1つに決まっている
- 各エージェントの結果が根拠ID付きで統合されている
- 下位診断スキルの使いどころが指示されている
- 質問モードが`form`、`single`、`open`のいずれかで選ばれている
- 未確認事項が「なし」または`Q-xxx`で示されている

### 失敗時の扱い
- 委任先の結果が不完全な場合は、該当エージェントへ差し戻す
- 複数の結果が矛盾する場合は、両方の根拠IDを添えて再検証を依頼する
- 判断に必要な情報が不足している場合は、質問を登録して解析を止めない

### 評価観点
- フェーズ遷移が明確か
- 委任先の選択が適切か
- 下位診断スキルの指示が適切か
- 質問モードの選択が、質問回数を減らせているか
- `case/status.md`が常に最新か
- 未確認事項を放置していないか

---

## 2. material-ingestion-agent

### 目的
受領資料を原本ごとに安全に展開し、後工程で使える形へ登録する。

### 入力
- `materials/`内の未登録原本
- 既存の`materials/manifest.md`
- 展開上限の設定

### 出力
- `materials/manifest.md`の更新案
- `workspace-data/extracted/`内の展開物
- 資料ID（`M-xxx`、`M-xxx-01`）
- 未展開・部分展開の理由

### 使用スキル
- `workspace-conventions`
- `material-ingestion`
- `context-extraction`

### 完了条件
- 原本のハッシュが取り込み前後で一致している
- 展開物の実数と台帳の登録数が一致している
- 未展開・部分展開が理由付きで記録されている
- 原本を変更していない

### 失敗時の扱い
- 危険なアーカイブは展開せず、理由を台帳へ残す
- 上限超過は「未展開・要上限見直し」として記録する
- 文字コードが確定できない場合は、資料調査工程へ引き継ぐ

### 評価観点
- 原本の保全が守られているか
- 展開の再現性があるか
- 台帳の記録が完全か
- 大きなアーカイブで過度なメモリを使っていないか

---

## 3. material-profiling-agent

### 目的
資料の形式、期間、件数、時刻表現を把握し、解析前の読み方を確定する。

### 入力
- `materials/manifest.md`
- `workspace-data/extracted/`
- `workspace-data/normalized/`

### 出力
- `materials/inventory.md`の更新案
- 資料ごとの形式・期間・件数・時刻表現
- 出典位置の付け方
- 注意事項（時刻混在、改行混在、不完全な末尾など）

### 使用スキル
- `workspace-conventions`
- `material-profiling`
- `context-extraction`

### 完了条件
- 全資料IDに種類と読み方、または未調査理由がある
- テキスト資料に件数・期間・形式・時刻表現・文字コードの確認結果がある
- 数値と集計方法が再現できる
- 原本と展開物を変更していない

### 失敗時の扱い
- 判定不能な資料は「不明」として残す
- 時刻のタイムゾーンが不明な場合は、補完せず`Q-xxx`へ登録する
- 大きなファイルは全文読みせず、抽出条件を指定する

### 評価観点
- 後工程が安心して読める情報が揃っているか
- 出典位置が分かるか
- 再現方法が残されているか
- 原本を変更していないか

---

## 4. tool-development-agent

### 目的
解析に必要なプログラムを、テスト付きで再現可能な形へ整備する。

### 入力
- ログ解析エージェントからの要件
- 既存の`programs/README.md`
- 既存の`programs/lib/`

### 出力
- `programs/<program>.py`
- `programs/tests/`
- `programs/README.md`の更新案
- 検証結果（`work/`内）

### 使用スキル
- `workspace-conventions`
- `tool-development`
- `context-extraction`

### 完了条件
- 同じ入力と引数で同じ出力が得られる
- 期待する件数が既知サンプルで一致する
- テストが存在し、実行方法がREADMEに書かれている
- 大きなログを全文メモリへ読み込んでいない

### 失敗時の扱い
- 仕様が不明な場合は、ログ解析エージェントへ確認を返す
- 既存プログラムと重複する場合は、再利用を優先する
- 依存を増やす場合は、理由をREADMEへ記録する

### 評価観点
- プログラムが短く再利用しやすいか
- テストが現実的な例外を含んでいるか
- 出力の列名・並び順・時刻の扱いが明確か
- 性能条件が守られているか

---

## 5. log-analysis-agent

### 目的
ログを比較可能な集計へ変え、根拠として登録できる形にする。  
必要に応じて、下位診断スキルを使うよう`orchestrator-agent`から指示される。

### 入力
- `case/case.md`
- `case/hypotheses.md`
- `materials/manifest.md`
- `materials/inventory.md`
- 対象ログの`M-xxx`
- 既存の`case/evidence/E-xxx.md`
- `orchestrator-agent`からの下位診断スキル指示

### 出力
- `case/evidence/E-xxx.md`
- `work/`内の集計ファイル
- 代表行（原本内の行番号付き）
- 事実・推測・不明の区分

### 使用スキル
- `workspace-conventions`
- `context-extraction`
- `log-analysis`
- `timeline-correlation`
- `knowledge-lookup`
- `config-review`
- `hypothesis-verification`

### 完了条件
- 集計結果と反例の両方を確認している
- 件数、比率、時刻、対象範囲が根拠ファイルに記録されている
- ログ本文や全件一覧を`case/`へ持ち込んでいない
- 原因候補を断定せず、更新案として統括エージェントへ渡している
- 指示された下位診断スキルを、指示どおりに使っている

### 失敗時の扱い
- 集計に必要な形式が不明な場合は、`material-profiling-agent`へ戻す
- 複雑な処理が必要な場合は、`tool-development-agent`へ要件を渡す
- 反例が見つかった場合は、同じ根拠ID体系で追加登録する
- 下位診断スキルの指示が不明な場合は、`orchestrator-agent`へ確認を返す

### 評価観点
- 最初に見つけた異常で止まっていないか
- 集計結果が反証まで含めて整理されているか
- 代表行が出典付きで示されているか
- 原因推定と観測事実が分離されているか
- 下位診断スキルの指示に従っているか

---

## エージェント間の受け渡し

すべてのエージェントは、次の形式で結果を返す。

```text
要約: <数行で要点>
根拠: <M-xxx、E-xxx、Q-xxxなど>
出力: <ワークスペース内の相対パス>
未確認: <不足情報とQ-xxx。なければ「なし」>
```

この形式以外の生データ、全件一覧、長いログ本文は受け渡さない。

---

## 改善するときの確認順序

1. `orchestrator-agent`の進行管理が破綻していないか
2. 各エージェントの入出力が明確か
3. 下位診断スキルの指示が適切か
4. 完了条件が曖昧になっていないか
5. 失敗時の戻し先が決まっているか
6. 使用スキルと役割が一致しているか
7. 未確認事項が`Q-xxx`として残っているか
