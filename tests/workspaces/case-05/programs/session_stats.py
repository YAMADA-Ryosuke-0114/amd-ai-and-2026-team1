#!/usr/bin/env python3
"""セッション統計解析プログラム。

ロから %SESSION-6-OPEN / %SESSION-6-CLOSE / %SESSION-6-ABORT の件数を数え、
FIN なし中断（%SESSION-6-ABORT）のセッション ID 一覧を CSV に出力する。

使い方:
    python3 programs/session_stats.py <ログファイル> <出力CSV>

出力CSVの書式:
    session_id
    1071
    1074
    ...（ID 昇順、数値ソート）

終了コード:
    0    成功
    2    引数異常・入力ファイル不在
    3    ABORT セッションなし（出力CSVはヘッダのみ作成）
"""

import csv
import re
import sys
from pathlib import Path

# 例: "... %SESSION-6-ABORT: session id=1199 aborted (no FIN received)"
SESSION_RE = re.compile(r"%SESSION-6-(OPEN|CLOSE|ABORT):\s+session id=(\d+)")


def main(argv):
    if len(argv) != 3:
        sys.stderr.write(
            "usage: python3 programs/session_stats.py <ログファイル> <出力CSV>\n"
        )
        return 2

    log_path = Path(argv[1])
    out_path = Path(argv[2])

    if not log_path.is_file():
        sys.stderr.write(f"error: input file not found: {log_path}\n")
        return 2

    counts = {"OPEN": 0, "CLOSE": 0, "ABORT": 0}
    abort_ids = []

    # ストリーム処理: ファイル全体をメモリに読まない（数百万行対応）
    with log_path.open("r", encoding="utf-8", errors="replace") as f:
        for line in f:
            m = SESSION_RE.search(line)
            if not m:
                continue
            kind = m.group(1)
            session_id = m.group(2)
            counts[kind] += 1
            if kind == "ABORT":
                abort_ids.append(session_id)

    # 再現性: 昇順・数値ソートで出力順を固定
    abort_ids_sorted = sorted(set(abort_ids), key=int)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["session_id"])
        for session_id in abort_ids_sorted:
            writer.writerow([session_id])

    total = counts["OPEN"] + counts["CLOSE"] + counts["ABORT"]
    abort_lines = counts["ABORT"]
    sys.stdout.write(
        "SESSION counts: OPEN={open} CLOSE={close} ABORT={abort} (total={total})\n".format(
            open=counts["OPEN"],
            close=counts["CLOSE"],
            abort=counts["ABORT"],
            total=total,
        )
    )
    sys.stdout.write(
        "ABORT sessions (unique): {n} -> {path}\n".format(
            n=len(abort_ids_sorted), path=out_path
        )
    )
    preview = ", ".join(abort_ids_sorted[:5])
    sys.stdout.write("ABORT id sample: {preview}{more}\n".format(
        preview=preview,
        more=" ..." if len(abort_ids_sorted) > 5 else "",
    ))

    if abort_lines == 0:
        sys.stderr.write("warning: no %SESSION-6-ABORT entries found\n")
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
