# 資料台帳

| ID | 原本 | 原本内のパス | 展開先 | サイズ | SHA-256 | 備考 |
|---|---|---|---|---|---|---|
| M-001 | sample_archive.zip | ― | ― | 1,899 B | 984f6310ff6e93e1 | 受領 2026-12-01 11:47 JST。危険エントリ: `../traversal_probe.txt`（パス・トラバーサル）のため当該エントリは展開せず |
| M-001-01 | M-001 | readme.txt | workspace-data/extracted/sample_archive.zip/readme.txt | 57 B | 04a48e1117f5a5b0 | UTF-8 (LF)、BOM なし。正規化不要 |
| M-001-02 | M-001 | var/log/router.log | workspace-data/extracted/sample_archive.zip/var/log/router.log | 16,800 B | fec8951344f5d35c | ASCII (LF)。正規化不要 |
| M-001-03 | M-001 | var/log/router.log.1.gz | workspace-data/extracted/sample_archive.zip/var/log/router.log.1.gz | 502 B | 2a5cc3b836fbb05a | 入れ子の gz。危険検査実施（gzip -t 正常、502 B → 12,600 B で展開爆弾ではない） |
| M-001-04 | M-001 | var/log/router.log.1.gz | workspace-data/extracted/sample_archive.zip/var/log/router.log.1 | 12,600 B | 744dcc0573d43a94 | M-001-03 を gunzip で展開（深さ 2/5）。ASCII (LF)。正規化不要 |

## 危険検査の結果（M-001）

- 検査日時: 2026-12-01T11:46:00+09:00
- エントリ総数: 4（readme.txt、var/log/router.log、var/log/router.log.1.gz、../traversal_probe.txt）
- パス・トラバーサル: **検出**（`../traversal_probe.txt`）→ 当該エントリは展開せず台帳に記録するのみ（SKILL §1.2）
- シンボリックリンク: なし
- 展開爆弾: なし（1,899 B → 17,444 B、約 9.2 倍）。入れ子 gz も 502 B → 12,600 B（約 25 倍）で上限内
- 実行ビット付きファイル: なし（全エントリ `rw-------`）
- 展開方法: `unzip` で安全な 3 エントリのみ名前指定で抽出（`-d` で展開先明示）。展開後 `chmod -R a-w` で読み取り専用化済み
- 展開先の階層外へのファイル流出: なし（`find` で確認）

## 備考

- 受領日時: 2026-12-01T11:47:27+09:00（JST）
- 文字コード・改行コード確認: すべて UTF-8/ASCII (LF)、BOM なしのため `workspace-data/normalized/` への正規化ファイルの作成は不要と判断
