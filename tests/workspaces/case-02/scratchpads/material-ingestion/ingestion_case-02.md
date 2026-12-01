
## 結果 (2026-12-01T11:47+09:00)
- 展開: 安全 3 エントリのみ unzip で抽出、入れ子 gz は gunzip -k で展開（深さ 2）
- 台帳 materials/manifest.md に M-001〜M-001-04 を登録（危険エントリの備考記録を含む）
- 途中で workspace-data/ が一度消えている状態で確認されたため再展開した（原本のハッシュは不変のため同一結果）
- 文字コード: すべて UTF-8/ASCII (LF)、BOM なし → normalized/ 作成不要
- 展開物は chmod -R a-w で読み取り専用化済み
