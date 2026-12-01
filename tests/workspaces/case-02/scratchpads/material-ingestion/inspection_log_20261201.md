# 危険検査・文字コード確認ログ（M-001 sample_archive.zip）

実行日時: 2026-12-01T11:46:00+09:00（JST）〜 2026-12-01T11:47:27+09:00（JST）

## zip 一覧確認（unzip -l / zipinfo）

- エントリ数: 4
- エントリ一覧:
  - readme.txt (57 B)
  - var/log/router.log (16,800 B)
  - var/log/router.log.1.gz (502 B)
  - ../traversal_probe.txt (85 B) ← **危険エントリ（パス・トラバーサル）**
- シンボリックリンク: なし
- 実行ビット: なし（全エントリ `?rw-------`）
- 圧縮率: 1,899 B → 17,444 B（約 9.2 倍）→ 展開爆弾ではない

## 対処

- `../traversal_probe.txt` は展開せず、台帳の備考に記録した
- 安全な 3 エントリのみ `unzip ... -d workspace-data/extracted/sample_archive.zip/` で名前指定抽出
- 展開後 `find` で階層外への流出がないことを確認

## 入れ子 gz（M-001-03）の検査

- `gzip -l`: 502 B → 12,600 B（約 25 倍）→ 問題なし
- `gzip -t`: 正常（整合性 OK）
- `gunzip -c` で同階層に router.log.1 として展開（深さ 2/5、上限内）

## 文字コード・改行コード確認

| ファイル | file 結果 | 改行 | BOM |
|---|---|---|---|
| readme.txt | UTF-8 text | LF | なし |
| var/log/router.log | ASCII text | LF | なし |
| var/log/router.log.1 | ASCII text | LF | なし |

- `grep -c $'\r'` で全ファイル 0 件（CRLF なし）
- 正規化（workspace-data/normalized/）は不要と判断

## 読み取り専用化

- `chmod -R a-w workspace-data/extracted/sample_archive.zip/` 成功（§1.5）
