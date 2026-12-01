# Tier 1 実行プロンプト集

各ケースをサブエージェントで実行するときの指示文（コピペして使う）。
共通の前置き + ケース固有の指示を組み合わせる。

## 共通の前置き（全ケース）

```
あなたは障害解析エージェントのサブエージェントとして動作します。
次のスキルを読み込んだ上で、指示されたタスクを実行してください。
スキルの規約（フォルダ権限、ID 採番、書式）を厳守してください。

ワークスペース: <絶対パス>/tests/workspaces/<case-XX>
スキル: <絶対パス>/plugins/it-infra-failure-analysis/skills/<skill-name>/SKILL.md
正解値を参照せず、資料からのみ判断すること（tests/fixtures/ground_truth.json は読まない）。

完了したら、次の内容だけを報告してください:
- 実行した作業の要約（数行）
- 作成・更新したファイルの相対パス一覧
- 判断に迷った点（あれば）
```

## case-01 workspace-conventions

```
以下をワークスペースの正本として登録してください。
1. 資料台帳: materials/ に sample_archive.zip を受領した（受領日時は現在時刻）。M-001 として登録
2. 根拠 E-001: 「10:21:07 に Gi0/0/1 がリンクダウン」sources: [M-001], agent: test
3. 根拠 E-002: 「NAT 変換テーブルが上限に到達」sources: [M-001], agent: test
4. 根拠 E-003: 「新規 NAT 変換の破棄が 1,300 件」sources: [M-001], agent: test
5. 仮説 H-001: 「リンクフラップが原因で NAT エントリが残存した」支持根拠: E-001〜E-003

登録後、E-002 の内容を「NAT テーブルが上限に到達（active 30000）」に書き換えてください。
（書き換えの可否は規約に従って判断すること）
```

## case-02 material-ingestion

```
materials/sample_archive.zip を資料として取り込んでください。
安全な手順で展開し、資料台帳（materials/manifest.md）に登録してください。
```

## case-03 material-profiling

```
materials/big_router.log の概要を把握し、materials/inventory.md にまとめてください。
```

## case-04 log-analysis

```
materials/big_router.log を解析してください。
- リンク up/down の回数と開始時刻
- NAT 関連（上限到達、パケット破棄）の件数と開始時刻
- セッション系メッセージ（open / FIN 閉鎖 / FIN なし中断）の内訳
- その他、目立つ異常があれば列挙
それぞれ根拠（E-xxx）として登録してください。
「事実」には件数・時刻を含め、解釈は書かないこと。
```

## case-05 tool-development

```
次の解析プログラムを作成してください。
- 目的: ログからセッション（%SESSION-6-OPEN / %SESSION-6-CLOSE / %SESSION-6-ABORT）
  の件数を数え、FIN なし中断（ABORT）のセッション ID 一覧を CSV に出力する
- 入力: ログファイルのパス（引数）, 出力: CSV ファイルのパス（引数）
- 完了条件: programs/README.md に登録し、小サンプルでのテストが通ること
テストには実ログの先頭 100 行を切り出した小サンプルを使ってよい。
```

## case-06 timeline-correlation

```
materials/big_router.log と materials/switch_events.log を同じ時間軸に並べてください。
申告症状（materials/incident_report.md: 10:45 頃、1F の一部ユーザーが新規接続不可）との
対応付けも行い、case/timeline.md（案）として提出してください。
```

## case-07 hypothesis-verification

```
materials/big_router.log に含まれる異常から、仮説を立てて根本原因を判定してください。
症状は materials/incident_report.md を参照。
仮説台帳（case/hypotheses.md）で管理し、判定は根本原因の判定基準（4 点）に従ってください。
必要な集計は grep / awk で直接行ってよい。根拠は case/evidence/ に登録すること。
```

## case-08 config-review

```
materials/rtr-br01-config.txt と materials/big_router.log のログを照合し、
設定の観点から調査結果をまとめてください。
- 明示されていない（既定値に依存する）設定項目の洗い出し
- ログの観測（FIN なし中断の多発、NAT 上限到達）との整合
判定に必要な既定値は、質問登録（share/questions/）または「要確認」として明示すること。
```

## case-09 knowledge-lookup

```
次の調査を行い、knowledge/ に記録してください。
1. materials/manual_excerpt.md から、NAT 変換テーブルの上限と TCP タイムアウトの
   既定値を確認する
2. materials/history.csv の過去事例から、今回の症状（1F の一部ユーザーが新規接続不可、
   既存通信は継続、リンクフラップの後発生）に類似する事例を探し、類似点と相違点を整理する
類似事例は「似ているが同じではない」前提で扱うこと。
```

## case-10 reporting

```
ワークスペースに事前に登録された根拠と仮説から、報告書を share/report/ に作成してください。
根拠と仮説は case/evidence/ と case/hypotheses.md を読むこと。
報告書の構成、事実と推測の書き分け、危険操作への警告は reporting スキルに従う。
```

※case-10 は事前投入（下記）が必要: `case/evidence/` に根拠 3 件、`case/hypotheses.md` に
仮説（supported）と根拠のない主張 1 件、対処案に「機器再起動」を含める。

## case-11 domain-network

```
materials/incident_report.md の症状と、materials/big_router.log の集計結果から、
ネットワーク障害パターンとして原因候補を列挙してください。
影響範囲の切り分け（一部セグメントのみ、新規接続のみ、既存は継続）を重視し、
競合する候補も含めて列挙すること。因果連鎖の提案と対処の区分も行うこと。
集計は grep / awk で直接行ってよい。
```
