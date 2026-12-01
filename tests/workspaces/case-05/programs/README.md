# programs

解析プログラムの台帳。追加・変更時は本テーブルに登録すること（tool-development スキル 2.4）。

| プログラム | 目的 | 入力 | 出力 | 使い方 | テスト |
|---|---|---|---|---|---|
| session_stats.py | %SESSION-6-OPEN/CLOSE/ABORT の件数集計と、FIN なし中断（ABORT）セッション ID 一覧の CSV 出力 | ログファイル（syslog 形式、`%SESSION-6-*` 行） | ABORT セッション ID 一覧 CSV（`work/` 配下等）、件数の要約（標準出力） | `python3 programs/session_stats.py <ログファイル> <出力CSV>` | tests/run_tests.py |

## 備考

- 依存: Python 標準ライブラリのみ（csv, re, sys, pathlib）
- 出力 CSV の並びはセッション ID の昇順（数値ソート）で固定。同一入力には同一出力を返す
- 終了コード: 0=成功 / 2=引数異常・入力不在 / 3=ABORT なし（ヘッダのみの CSV を出力）
