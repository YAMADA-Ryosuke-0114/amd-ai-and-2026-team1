# amd-ai-and-2026-team1

ネットワーク障害解析AIエージェント用のリポジトリ。

## スキル構成

障害解析に使うスキル一覧と構成図は、次のページにまとめている。

- [plugins/it-infra-failure-analysis/README.md](plugins/it-infra-failure-analysis/README.md)
- [plugins/it-infra-failure-analysis/docs/skill-map.svg](plugins/it-infra-failure-analysis/docs/skill-map.svg)
- [plugins/it-infra-failure-analysis/docs/staff-guide.md](plugins/it-infra-failure-analysis/docs/staff-guide.md)
- [plugins/it-infra-failure-analysis/docs/agent-orchestration.md](plugins/it-infra-failure-analysis/docs/agent-orchestration.md)

## 目的

1. 顧客の曖昧な初回申告を、少数回の質問で必要情報へ変える
2. ログや文書を全文読みせず、必要な部分だけを切り取る
3. 解析結果を、根拠IDと出典付きで再現できる形に保つ
4. 怒っている顧客にも、誠意と配慮が伝わる文体で対応する

## 障害受付と解析の経過を見る画面

リンクを開いてフォームを記入すると、同じ画面に解析の経過が流れるWebアプリを `app/` に置いている。モデルやAPIキーが無くても、練習モードで画面の流れを試せる。

```bash
python3 app/server.py --mode practice
```

使い方と注意は [app/README.md](app/README.md) を参照。
