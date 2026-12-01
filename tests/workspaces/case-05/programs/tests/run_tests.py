#!/usr/bin/env python3
"""programs/ 配下のテスト一括実行スイプト。

使い方:
    python3 programs/tests/run_tests.py

各テストは「入力 → 期待出力」の組で表現する（内部実装はテストしない）。
"""

import subprocess
import sys
import tempfile
from pathlib import Path

PROGRAMS_DIR = Path(__file__).resolve().parent.parent
WORKSPACE_DIR = PROGRAMS_DIR.parent
SESSION_STATS = PROGRAMS_DIR / "session_stats.py"


def run_session_stats_tests() -> list[str]:
    """session_stats.py のテスト（小サンプル → 期待出力）。"""
    failures = []

    sample = PROGRAMS_DIR / "tests" / "data" / "session_sample_head100.log"
    # 手数えした期待値（materials/big_router.log の一部を切り出したサンプル）:
    #   OPEN=36, CLOSE=14, ABORT=20、ABORT セッション ID は下記 20 件（昇順・数値ソート）
    expected_ids = [
        "1071", "1074", "1089", "1109", "1114",
        "1119", "1128", "1168", "1247", "1249",
        "1260", "1278", "1334", "1419", "1451",
        "1504", "1519", "1521", "1545", "1559",
    ]
    # 標準出力の要約行（出力パス行は tempdir 依存のため比較対象外）
    expected_stdout_first_line = "SESSION counts: OPEN=36 CLOSE=14 ABORT=20 (total=70)"

    with tempfile.TemporaryDirectory() as td:
        out_csv = Path(td) / "abort_ids.csv"
        proc = subprocess.run(
            [sys.executable, str(SESSION_STATS), str(sample), str(out_csv)],
            capture_output=True, text=True,
        )
        if proc.returncode != 0:
            failures.append(
                f"session_stats: exit={proc.returncode} (expected 0) stderr={proc.stderr}"
            )
            return failures
        stdout_lines = proc.stdout.splitlines()
        if not stdout_lines or stdout_lines[0] != expected_stdout_first_line:
            failures.append(
                f"session_stats: unexpected stdout first line:\n"
                f"  got:  {stdout_lines[0] if stdout_lines else None!r}\n"
                f"  want: {expected_stdout_first_line!r}"
            )
        lines = out_csv.read_text(encoding="utf-8").splitlines()
        got_ids = lines[1:]  # 1 行目はヘッダ
        if lines[0] != "session_id":
            failures.append(f"session_stats: bad CSV header: {lines[0]!r}")
        if got_ids != expected_ids:
            failures.append(
                "session_stats: ABORT id list mismatch:\n"
                f"  got:  {got_ids}\n  want: {expected_ids}"
            )

    # 異常系: 入力ファイル不在は終了コード 2
    with tempfile.TemporaryDirectory() as td:
        proc = subprocess.run(
            [sys.executable, str(SESSION_STATS), str(Path(td) / "no_such.log"),
             str(Path(td) / "out.csv")],
            capture_output=True, text=True,
        )
        if proc.returncode != 2:
            failures.append(
                f"session_stats: missing-file exit={proc.returncode} (expected 2)"
            )

    # 異常系: ABORT なしの入力は終了コード 3（ヘッダのみの CSV）
    with tempfile.TemporaryDirectory() as td:
        abort_free = Path(td) / "no_abort.log"
        abort_free.write_text(
            "2026-11-17 09:00:50 JST rtr-br01 %SESSION-6-OPEN: session id=1 opened from 10.0.0.1 to 192.0.2.20:443\n"
            "2026-11-17 09:01:00 JST rtr-br01 %SESSION-6-CLOSE: session id=1 closed (FIN from 10.0.0.1)\n",
            encoding="utf-8",
        )
        out_csv = Path(td) / "out.csv"
        proc = subprocess.run(
            [sys.executable, str(SESSION_STATS), str(abort_free), str(out_csv)],
            capture_output=True, text=True,
        )
        if proc.returncode != 3:
            failures.append(
                f"session_stats: no-abort exit={proc.returncode} (expected 3)"
            )
        if out_csv.read_text(encoding="utf-8").splitlines() != ["session_id"]:
            failures.append("session_stats: no-abort CSV should be header-only")

    return failures


def main() -> int:
    all_failures = []
    all_failures += run_session_stats_tests()

    if all_failures:
        print(f"FAILED ({len(all_failures)}):")
        for f in all_failures:
            print(f"  - {f}")
        return 1
    print("all tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
