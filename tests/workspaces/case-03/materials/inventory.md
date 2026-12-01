# 資料インベントリ (materials inventory)

ワークスペース: tests/workspaces/case-03
作成日: 2026-12-01 (material-profiling スキル適用)

## 資料一覧

| ID | ファイル | 種類 | 期間 | 行数 | 形式・時刻表現 | 注意 |
|---|---|---|---|---|---|---|
| M-003-01 | big_router.log | ルータ syslog (rtr-br01) | 2026-11-17 09:00:00 〜 11:59:59 JST (約3時間) | 29,574 (実測 wc -l) | テキスト形式 syslog風: `YYYY-MM-DD HH:MM:SS JST <host> %FACILITY-SEVERITY-MNEMONIC: <msg>`。ミリ秒なし、JST 明示、ホストは rtr-br01 単一 | 時系列は全 180 分が欠落なくカバーされ、時刻の逆行・不連続なし。大量の DHCP lease ノイズ (全体の約83%) に埋もれない注意。sev-4 NAT 障害と session 群が解析対象の本質 |

## 時刻表現の推定根拠 (代表行)

- 先頭行: `2026-11-17 09:00:00 JST rtr-br01 %DHCPD-6-LEASE: DHCP lease assigned to 10.10.20.12`
- 最終行: `2026-11-17 11:59:59 JST rtr-br01 %SYS-6-CONFIG: configured from console by netadmin01`
- 中間 (15000行目付近): `2026-11-17 10:31:50 JST rtr-br01 %DHCPD-6-LEASE: DHCP lease assigned to 10.10.20.44`
- 先頭・中間・末尾で形式の変化なし。すべて `YYYY-MM-DD HH:MM:SS JST` (ミリ秒なし、UTC オフセット表記は「JST」文字列のみ)

## メッセージ種別の頻度 (grep -c 集計)

| facility-severity-mnemonic | 件数 | severity | 内容サンプル |
|---|---|---|---|
| %DHCPD-6-LEASE | 24,521 | 6 | DHCP lease assigned to 10.10.x.x |
| %SYS-6-CONFIG | 2,477 | 6 | configured from console by netadmin01 |
| %NAT-4-DROP | 1,300 | 4 | NAT translation rejected, packet dropped from ... to ... |
| %SESSION-6-OPEN | 580 | 6 | session id=NNNN opened from ... to ...:443 |
| %SESSION-6-ABORT | 380 | 6 | session id=NNNN aborted (no FIN received) |
| %SESSION-6-CLOSE | 200 | 6 | session id=NNNN closed (FIN from ...) |
| %NAT-4-TOOMANY | 48 | 4 | NAT translation table slot exhausted (active 30000, limit 30000) |
| %LINK-3-UPDOWN | 28 | 3 | Interface Gi0/0/1, changed state to down/up |
| %LINEPROTO-5-UPDOWN | 28 | 5 | Line protocol on Interface Gi0/0/1, changed state to down/up |
| %SYS-3-RESOURCE | 12 | 3 | Resource allocation failure for process 'INSPECT' |

severity 別合計: sev-3=40, sev-4=1,348, sev-5=28, sev-6=28,158 (計 29,574 = 全行。facility タグのない行は 0 件)

## その他の確認事項

- **形式の統一性**: ASCII text、全行が同一の syslog 風書式。フィールド数のばらつき (10〜15) は本文トークン数の差のみで、形式の混在ではない
- **タイムゾーン**: 全行「JST」表記。ローテーション境目での形式変化なし (単一ファイル)
- **期間の連続性**: 全 180 分すべてに出力あり (1分以上の欠落なし)。時刻逆行 0 件 (awk による単調性チェック)
- **複数ファイル**: materials/ 配下は big_router.log の 1 ファイルのみ。重複・欠落チェックの対象なし
- **error 文字列**: 大文字小文字を問わない「error」を含む行は 0 件 (障害兆候は facility-severity で判断する必要がある)
