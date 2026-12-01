# ネットワーク障害解析AIエージェント

顧客の初回申告を整理し、必要な資料だけを取り込んで、根拠付きの原因候補を作るためのスキル一式です。

## 目的

1. 顧客の曖昧な申告を、少数回の質問で必要情報へ変える
2. ログや文書を全文読みせず、必要な部分だけを切り取る
3. 解析結果を、根拠IDと出典付きで再現できる形に保つ
4. 怒っている顧客にも、誠意と配慮が伝わる文体で対応する

## 最初に見るページ

- [スキル一覧](plugins/skills/README.md)
- [クイックリファレンス](plugins/skills/quick-reference.md)
- [スキル構成図](plugins/skills/skill-map.svg)
- [共通ルールの図](plugins/skills/workspace-conventions.svg)
- [共通ルールの画像](plugins/skills/workspace-conventions.png)
- [社員向けガイド](plugins/skills/staff-guide.md)

## 全体の流れ

1. **受付**
   - 顧客の申告をそのまま記録する
   - 不足している情報を整理する
2. **聞き取り**
   - 1回の連絡には1問だけの短い質問を送る
   - 顧客の気持ちを理解する文面を先頭に置く
3. **資料の取り込み**
   - 原本を変更せずに安全に展開する
   - 形式、期間、時刻表現を把握する
4. **解析**
   - 必要な行だけを有限件数で切り取る
   - 集計、対応付け、異常開始点と根拠を整理する
5. **報告**
   - 事実・推測・不明を分けて示す
   - 根拠IDと出典を付けて報告する

## 使うスキル

初回申告だけの段階では、次の4つだけを使います。

1. `workspace-conventions`
2. `intake-triage`
3. `customer-intake-ux`
4. `clarifying-questions`

資料が届いた段階で、次の5つを追加します。

1. `material-ingestion`
2. `material-profiling`
3. `context-extraction`
4. `log-analysis`
5. `tool-development`

## 守るべきルール

- `materials/` の原本は変更・削除しない
- `case/` の正本はオーケストレーターだけが更新する
- `case/evidence/` は追記のみとし、既存ファイルを上書きしない
- ID（`M-`、`E-`、`H-`、`Q-`、`D-`）は再利用しない
- 大きなファイルの全文読み込みや、件数無制限の出力をしない
- 本番環境へ接続せず、実機を操作しない
- 顧客の個人情報や環境情報を外部へ送らない
