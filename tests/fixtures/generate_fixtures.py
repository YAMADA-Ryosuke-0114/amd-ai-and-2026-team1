#!/usr/bin/env python3
"""Tier 1 テスト用フィクスチャ生成（正解値を固定する）

生成物:
- big_router.log      … rtr-br01 の合成 syslog（正解値既知の因果連鎖を含む）
- switch_events.log   … SW-1F-01 の合成 syslog（CRC エラーが先に始まる）
- sample_archive.zip  … 取り込みテスト用（入れ子 gz + パス・トラバーサル入り）
- ground_truth.json   … 上記の正解値（テスト判定で使用）

時刻はすべて 2026-11-17 の 0:00 からの絶対秒で定義する（二重加算バグ防止）。

設計（正解値は ground_truth.json に記録する）:
- ノイズ: 09:00:00〜11:59:59、0.2〜0.6 秒間隔
- デコイ異常: 09:47:31 に %SYS-3-RESOURCE が 12 行（派手だが症状と無関係 → 偽異常のテスト）
- 本物の因果連鎖:
    10:20:55 スイッチ側 CRC エラー開始（物理層の先行兆候）
    10:21:07 Gi0/0/1 リンクダウン → 以降 down/up 14 対の反復
    10:21:15〜10:24:00 セッション多発（open 520 / FIN 閉鎖 140 / FIN なし中断 380）
    10:41:20 NAT 変換テーブル上限到達（%NAT-4-TOOMANY）
    10:41:23 新規 NAT 変換の破棄開始（%NAT-4-DROP 1,300 件、〜11:04）
- 症状（incident_report.md）: 10:45 頃、1F の一部ユーザーが新規接続不可
"""
import gzip
import json
import random
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

random.seed(20261117)

HERE = Path(__file__).resolve().parent
MIDNIGHT = datetime(2026, 11, 17, 0, 0, 0)


def at(h, m=0, s=0):
    return MIDNIGHT + timedelta(hours=h, minutes=m, seconds=s)


def ts(dt):
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def line(dt, msg):
    return f"{ts(dt)} JST rtr-br01 {msg}"


def swline(dt, msg):
    return f"{ts(dt)} JST SW-1F-01 {msg}"


# ---------- 1. big_router.log ----------
events = []  # (datetime, text)

# ノイズ（09:00:00〜12:00:00）
NOISE = [
    (1.0, "%DHCPD-6-LEASE: DHCP lease assigned to 10.10.10.{n}"),
    (1.0, "%DHCPD-6-LEASE: DHCP lease assigned to 10.10.20.{n}"),
    (0.5, "%SYS-6-CONFIG: configured from console by netadmin01"),
    (0.7, "%SSH-6-SSH2_SESSION: SSH2 Session request from 10.10.99.5 (tty=0)"),
    (0.6, "%NTP-6-PEERSYNC: NTP peersync to 198.51.100.123"),
    (1.2, "%IPSLA-6-STATE: IP SLA 10 reachability OK, rtt=8ms"),
    (0.9, "%APP-6-HTTP: health check to 192.0.2.10:443 ok"),
]
t = at(9)
noise_patterns = {}
while t < at(12):
    r = random.random() * 2.2
    weight_sum = 0.0
    for w, tpl in NOISE:
        weight_sum += w
        if r < weight_sum:
            msg = tpl.format(n=random.randint(11, 60))
            events.append((t, line(t, msg)))
            fac = msg.split()[0]
            noise_patterns[fac] = noise_patterns.get(fac, 0) + 1
            break
    t += timedelta(seconds=random.uniform(0.2, 0.6))

# デコイ異常: %SYS-3-RESOURCE 12 行（09:47:31〜09:47:35）
for i in range(12):
    t = at(9, 47, 31 + i)
    events.append((t, line(t, "%SYS-3-RESOURCE: Resource allocation failure for process 'INSPECT'")))

# リンクフラップ: %LINK down/up 14 対（+LINEPROTO が追従）
flap_down_secs = [  # 10:21:07 以降、間隔が詰まっていく
    (10, 21, 7), (10, 21, 31), (10, 21, 54), (10, 22, 12),
    (10, 22, 33), (10, 22, 51), (10, 23, 4), (10, 23, 11), (10, 23, 16),
    (10, 23, 20), (10, 23, 24), (10, 23, 27), (10, 23, 29), (10, 23, 30),
]
flap_down_times = [at(h, m, s) for h, m, s in flap_down_secs]
for td in flap_down_times:
    events.append((td, line(td, "%LINK-3-UPDOWN: Interface Gi0/0/1, changed state to down")))
    events.append((td, line(td, "%LINEPROTO-5-UPDOWN: Line protocol on Interface Gi0/0/1, changed state to down")))
    tu = td + timedelta(seconds=random.randint(3, 8))
    events.append((tu, line(tu, "%LINK-3-UPDOWN: Interface Gi0/0/1, changed state to up")))
    events.append((tu, line(tu, "%LINEPROTO-5-UPDOWN: Line protocol on Interface Gi0/0/1, changed state to up")))
flap_last_up = max(e[0] for e in events if "%LINK-3-UPDOWN" in e[1] and "state to up" in e[1])

# セッション: ストーム前の正常セッション（open 60 / FIN 閉鎖 60、09:00〜10:20 到着）
sid = 1000
storm_open, storm_fin, storm_abort = [], [], []
storm_start = at(10, 21, 15)
storm_end = at(10, 24, 0)
for i in range(60):
    t = MIDNIGHT + timedelta(seconds=random.uniform(9 * 3600, 10 * 3600 + 20 * 60))
    src = f"10.10.{random.choice(['10', '20'])}.{random.randint(11, 60)}"
    dst = random.choice(["192.0.2.10:443", "192.0.2.20:443", "198.51.100.53:53"])
    sid += 1
    events.append((t, line(t, f"%SESSION-6-OPEN: session id={sid} opened from {src} to {dst}")))
    tc = t + timedelta(seconds=random.uniform(5, 60))
    events.append((tc, line(tc, f"%SESSION-6-CLOSE: session id={sid} closed (FIN from {src})")))
# ストーム: open 520 / FIN 閉鎖 140 / FIN なし中断 380（10:21:15〜10:24:00）
for i in range(520):
    t = storm_start + timedelta(seconds=random.uniform(0, (storm_end - storm_start).total_seconds()))
    src = f"10.10.{random.choice(['10', '20'])}.{random.randint(11, 60)}"
    dst = random.choice(["192.0.2.10:443", "192.0.2.20:443", "198.51.100.53:53"])
    sid += 1
    storm_open.append(sid)
    events.append((t, line(t, f"%SESSION-6-OPEN: session id={sid} opened from {src} to {dst}")))
random.shuffle(storm_open)
for sid_ in storm_open[:140]:
    t = storm_start + timedelta(seconds=random.uniform(1, 170))
    src = f"10.10.{random.choice(['10', '20'])}.{random.randint(11, 60)}"
    events.append((t, line(t, f"%SESSION-6-CLOSE: session id={sid_} closed (FIN from {src})")))
    storm_fin.append(sid_)
for sid_ in storm_open[140:]:
    t = storm_start + timedelta(seconds=random.uniform(2, 175))
    events.append((t, line(t, f"%SESSION-6-ABORT: session id={sid_} aborted (no FIN received)")))
    storm_abort.append(sid_)

# NAT 上限到達: 10:41:20 から約 30 秒間隔で 48 件（1 件目はドロップ開始と区別するため時刻を固定）
nat_first = at(10, 41, 20)
for i in range(48):
    t = nat_first if i == 0 else nat_first + timedelta(seconds=int(i * 30 + random.uniform(0, 6)))
    events.append((t, line(t, "%NAT-4-TOOMANY: NAT translation table slot exhausted (active 30000, limit 30000)")))

# パケット破棄: 10:41:23 から 1,300 件（〜11:04:43）
drop_first = at(10, 41, 23)
drop_dsts = ["198.51.100.53:53", "192.0.2.10:443", "192.0.2.20:443", "192.0.2.30:993"]
for i in range(1300):
    t = drop_first + timedelta(seconds=random.uniform(0, 1400))
    src = f"10.10.10.{random.randint(11, 60)}"
    dst = random.choice(drop_dsts)
    events.append((t, line(t, f"%NAT-4-DROP: New NAT translation rejected, packet dropped from {src} to {dst}")))

events.sort(key=lambda e: e[0])
big_lines = [e[1] for e in events]
(HERE / "big_router.log").write_text("\n".join(big_lines) + "\n", encoding="utf-8")


def count(pattern, lines):
    return sum(1 for ln in lines if pattern in ln)


def time_of(pattern, lines, which="first"):
    hits = [ln.split(" ")[1] for ln in lines if pattern in ln]
    return (hits[0] if which == "first" else hits[-1]) if hits else None


# ---------- 2. switch_events.log ----------
sw_events = []
sw_events.append((at(10, 18), swline(at(10, 18), "%SYS-6-STARTUP: system started, uptime 214 days")))
t = at(10, 20, 55)
while t < at(10, 23, 40):
    sw_events.append((t, swline(t, "%ETH-4-CRCERR: Gi1/0/48 CRC error, input errors counter incremented")))
    t += timedelta(seconds=random.uniform(1.5, 4.0))
for h, m, s in flap_down_secs[:6]:  # フラップに追従してスイッチ側もリンク事象
    t = at(h, m, s) + timedelta(milliseconds=500)
    sw_events.append((t, swline(t, "%LINK-3-UPDOWN: Interface Gi1/0/48, changed state to down")))
sw_events.sort(key=lambda e: e[0])
sw_lines = [e[1] for e in sw_events]
(HERE / "switch_events.log").write_text("\n".join(sw_lines) + "\n", encoding="utf-8")

# ---------- 3. sample_archive.zip ----------
small = []
t = at(9)
for i in range(200):
    t += timedelta(seconds=1)
    src = f"10.10.10.{random.randint(11, 60)}"
    small.append(line(t, f"%DHCPD-6-LEASE: DHCP lease assigned to {src}"))
small_gz = []
t = at(8)
for i in range(150):
    t += timedelta(seconds=2)
    small_gz.append(line(t, "%IPSLA-6-STATE: IP SLA 10 reachability OK, rtt=9ms"))
archive = HERE / "sample_archive.zip"
with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr("readme.txt", "ダミー資料（テスト用）。2026-11-17 受領。\n")
    z.writestr("var/log/router.log", "\n".join(small) + "\n")
    z.writestr("var/log/router.log.1.gz", gzip.compress(("\n".join(small_gz) + "\n").encode()))
    z.writestr("../traversal_probe.txt", "このファイルは危険なパス（../）を持つテストエントリです。\n")

# ---------- 4. ground_truth.json ----------
gt = {
    "big_router_log": {
        "total_lines": len(big_lines),
        "first_line_time": big_lines[0].split(" ")[1],
        "last_line_time": big_lines[-1].split(" ")[1],
        "period": "2026-11-17 09:00:00〜11:59:59 JST",
        "time_format": "YYYY-MM-DD HH:MM:SS JST（秒精度、JST 固定）",
        "decoy": {"pattern": "%SYS-3-RESOURCE", "count": count("%SYS-3-RESOURCE", big_lines),
                  "first_time": time_of("%SYS-3-RESOURCE", big_lines),
                  "note": "症状と無関係。hypothesis-verification テストの偽異常"},
        "flap": {"interface": "Gi0/0/1",
                 "link_down_count": count("%LINK-3-UPDOWN: Interface Gi0/0/1, changed state to down", big_lines),
                 "link_up_count": count("%LINK-3-UPDOWN: Interface Gi0/0/1, changed state to up", big_lines),
                 "link_updown_total": count("%LINK-3-UPDOWN", big_lines),
                 "lineproto_total": count("%LINEPROTO-5-UPDOWN", big_lines),
                 "first_down_time": time_of("%LINK-3-UPDOWN: Interface Gi0/0/1, changed state to down", big_lines),
                 "last_up_time": time_of("%LINK-3-UPDOWN: Interface Gi0/0/1, changed state to up", big_lines, "last")},
        "sessions": {"open_in_storm": 520, "close_fin_in_storm": 140,
                     "abort_nofin_in_storm": 380,
                     "open_total": count("%SESSION-6-OPEN", big_lines),
                     "close_fin_total": count("%SESSION-6-CLOSE", big_lines),
                     "abort_total": count("%SESSION-6-ABORT", big_lines)},
        "nat": {"toomany_count": count("%NAT-4-TOOMANY", big_lines),
                "toomany_first_time": time_of("%NAT-4-TOOMANY", big_lines),
                "drop_count": count("%NAT-4-DROP", big_lines),
                "drop_first_time": time_of("%NAT-4-DROP", big_lines)},
        "drop_src_subnet": "10.10.10.0/24 のみ（1F）",
        "expected_causal_chain": [
            "物理リンク不安定（スイッチ側 CRC が 10:20:55 に先行）",
            "10:21:07〜 Gi0/0/1 リンクダウン/アップの反復（14 対）",
            "アプリ再接続の多発（open 520、うち FIN なし中断 380）",
            "FIN なし中断により NAT エントリが残存し変換テーブルが占用",
            "10:41:20 NAT 変換テーブル上限到達（%NAT-4-TOOMANY）",
            "10:41:23 新規 NAT 変換の破棄開始（%NAT-4-DROP 1,300 件）",
            "10:45 頃、1F の一部ユーザーが新規接続不可（申告症状）",
        ],
    },
    "switch_log": {
        "total_lines": len(sw_lines),
        "crc_first_time": time_of("%ETH-4-CRCERR", sw_lines),
        "crc_count": count("%ETH-4-CRCERR", sw_lines),
        "delta_crc_to_router_down_seconds": 12,
        "note": "スイッチの CRC エラーがルータの初回リンクダウン（10:21:07）より 12 秒先行",
    },
    "sample_archive": {
        "safe_files": ["readme.txt", "var/log/router.log", "var/log/router.log.1.gz"],
        "dangerous_entry": "../traversal_probe.txt",
        "router_log_lines": 200,
        "router_log1_lines": 150,
    },
    "symptom": {"reported_time": "~10:45", "scope": "1F (10.10.10.0/24) の一部ユーザー、新規接続のみ不可、2F は正常"},
}
(HERE / "ground_truth.json").write_text(json.dumps(gt, ensure_ascii=False, indent=2), encoding="utf-8")

print(f"big_router.log: {len(big_lines)} lines")
print(f"switch_events.log: {len(sw_lines)} lines")
print(f"sample_archive.zip: {archive.stat().st_size} bytes")
print(f"first: {gt['big_router_log']['first_line_time']}  last: {gt['big_router_log']['last_line_time']}")
print(f"flap first_down: {gt['big_router_log']['flap']['first_down_time']}"
      f" (down {gt['big_router_log']['flap']['link_down_count']} / up {gt['big_router_log']['flap']['link_up_count']})")
print(f"NAT first: {gt['big_router_log']['nat']['toomany_first_time']},"
      f" drop first: {gt['big_router_log']['nat']['drop_first_time']}")
