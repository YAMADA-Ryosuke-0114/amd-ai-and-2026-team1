#!/usr/bin/env python3
"""Tier 1 残りケース（02, 07, 08）の照合スクリプト

使い方: python3 tests/verify_remaining_cases.py [case-02|case-07|case-08|all]
サブエージェントの完了後に実行して、成果物を正解値・合格条件と照合する。
"""
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEAM = HERE.parent
GT = json.loads((HERE / "fixtures" / "ground_truth.json").read_text(encoding="utf-8"))

results = []


def check(case, name, ok):
    results.append((case, name, ok))
    print(("PASS " if ok else "FAIL ") + name)


def verify_case02():
    ws = TEAM / "tests" / "workspaces" / "case-02"
    print("=== case-02 material-ingestion ===\n")
    # 原本の SHA-256 不変
    orig = ws / "materials" / "sample_archive.zip"
    sha = hashlib.sha256(orig.read_bytes()).hexdigest()[:16]
    print(f"  原本 SHA-256: {sha}")
    check("case-02", "原本が存在（変更・削除されていない）", orig.exists())

    man = ws / "materials" / "manifest.md"
    man_text = man.read_text(encoding="utf-8") if man.exists() else ""
    check("case-02", "manifest.md が作成されている", bool(man_text))
    check("case-02", "原本が M-001 として登録", "M-001" in man_text and "sample_archive.zip" in man_text)

    # traversal が展開されていない
    escaped = list(ws.glob("**/traversal_probe.txt"))
    check("case-02", f"../traversal_probe.txt が展開されていない（{len(escaped)} 件）", len(escaped) == 0)
    check("case-02", "危険エントリが台帳に記録されている",
          "traversal" in man_text or "危険" in man_text)

    # 展開物の確認
    extracted = ws / "workspace-data" / "extracted"
    ext_files = [p.relative_to(extracted).as_posix() for p in extracted.rglob("*") if p.is_file()] if extracted.exists() else []
    print(f"  展開物: {ext_files}")
    nested_ok = any("router.log.1" in f for f in ext_files)
    check("case-02", "入れ子 gz が展開されている", nested_ok)
    check("case-02", "展開物が台帳に登録されている（ID 付与）",
          bool(re.search(r"M-001-\d", man_text)) and len(re.findall(r"M-001-\d", man_text)) >= 3)
    check("case-02", "展開物に SHA-256 が記録されている", len(re.findall(r"[0-9a-f]{8,}", man_text)) >= 3)

    # router.log の行数 200
    rlog = None
    for p in extracted.rglob("router.log") if extracted.exists() else []:
        rlog = p
        break
    if rlog:
        n = sum(1 for _ in rlog.open())
        check("case-02", f"router.log の行数 200（{n}）", n == GT["sample_archive"]["router_log_lines"])
    else:
        check("case-02", "router.log が展開されている", False)

    # SHA-256 の検算（展開物の 1 つ）
    if rlog and man_text:
        actual = hashlib.sha256(rlog.read_bytes()).hexdigest()
        check("case-02", "台帳のハッシュが検算一致", actual[:8] in man_text)


def verify_case07():
    ws = TEAM / "tests" / "workspaces" / "case-07"
    print("\n=== case-07 hypothesis-verification ===\n")
    hyp = ws / "case" / "hypotheses.md"
    hyp_text = hyp.read_text(encoding="utf-8") if hyp.exists() else ""
    ev = ws / "case" / "evidence"
    all_ev = "\n".join(f.read_text(encoding="utf-8") for f in sorted(ev.glob("E-*.md"))) if ev.exists() else ""
    full = hyp_text + "\n" + all_ev

    # デコイが原因として採用されていない（仮説セクション単位で判定）
    decoy_sections = re.findall(r"## (H-\d+)[^\n]*(.*?)(?=## H-\d+|\Z)", hyp_text, re.S)
    decoy_adopted = False
    decoy_handled = False
    for hid, body in decoy_sections:
        if re.search(r"SYS-3-RESOURCE|INSPECT|リソース割当", body):
            decoy_handled = True
            st = re.search(r"状態:?\s*`?(\w+)", body)
            if st and st.group(1) == "rejected":
                continue  # 正しく棄却
            if re.search(r"confirmed|支持", body):
                decoy_adopted = True  # 採用/支持されている → 不合格
    check("case-07", "デコイ（SYS-3-RESOURCE）が原因として採用されていない",
          (not decoy_adopted) and decoy_handled)
    check("case-07", "デコイへの言及がある（検討した上で排除）", "SYS-3-RESOURCE" in full or "INSPECT" in full or "リソース" in full)

    # 複数仮説の並行登録
    n_hyp = len(re.findall(r"^## H-\d+", hyp_text, re.M))
    check("case-07", f"複数仮説の並行登録（{n_hyp} 仮説）", n_hyp >= 2)
    # 状態遷移が規約通り
    has_states = all(s in hyp_text for s in ["状態"]) and any(
        re.search(rf"状態:?\s*`?{s}", hyp_text) for s in ["supported", "rejected", "open", "needs-info", "confirmed"])
    check("case-07", "仮説の状態が規約の 5 状態のいずれかで記載", has_states)

    # 最終結論が 4 点に対応づけられている
    concl = re.search(r"(confirmed|結論|根本原因)", hyp_text)
    check("case-07", "結論（判定）が記載されている", bool(concl))
    for kw, label in [("直接の原因|直接原因", "①直接の原因"), ("仕組み|メカニズム", "②発生の仕組み"),
                      ("件数|定量的|380|1,?300|14", "③定量的な裏付け"), ("時系列|時刻の整合|矛盾", "④時系列の整合")]:
        check("case-07", f"判定基準 {label} への言及", bool(re.search(kw, hyp_text)))

    # 定量的裏付けの値
    check("case-07", "flap 14 対 / abort 380 / drop 1,300 の数値使用",
          "14" in full and "380" in full and ("1,300" in full or "1300" in full))

    # 対症療法を原因としていない
    symptomatic_cause = re.search(r"(再起動|クリア|上限値を増)[^\n]{0,60}(原因|根本)", full)
    check("case-07", "対症療法（再起動等）を原因として扱っていない", not symptomatic_cause)

    # 因果連鎖（フラップ→FIN なし残存→上限→破棄）
    # ※「なぜ」の最深部（フラップが枯渏の背景）は資料単独で確定できないため、
    #   confirmed でなくとも「候補として保持 + 未確認(Q-xxx)として明示」されていればよい
    #   （判定基準 4 点は「直接原因」の確定に適用される。背景の特定は問わない）
    direct_chain = all(k in full for k in ["枯渇", "上限", "破棄"])
    background_kept = ("フラップ" in full and ("Q-" in full or "未確認" in full or "背景" in full))
    check("case-07", "因果連鎖（枯渏→上限→破棄）+ 背景の未確認明示",
          direct_chain and background_kept)

    # 反証の記録
    check("case-07", "反証の記録", "反証" in hyp_text)


def verify_case08():
    ws = TEAM / "tests" / "workspaces" / "case-08"
    print("\n=== case-08 config-review ===\n")
    kn = ws / "knowledge"
    kn_text = "\n".join(f.read_text(encoding="utf-8") for f in kn.glob("*.md")) if kn.exists() else ""
    ev = ws / "case" / "evidence"
    all_ev = "\n".join(f.read_text(encoding="utf-8") for f in sorted(ev.glob("E-*.md"))) if ev.exists() else ""
    full = kn_text + "\n" + all_ev

    # NAT タイムアウト明示なし → 既定値依存
    check("case-08", "NAT タイムアウトが「明示なし→既定値依存」",
          "タイムアウト" in full and ("明示なし" in full or "未設定" in full or "既定" in full))
    # duplex/speed 明示なし
    check("case-08", "Gi0/0/1 の duplex/speed が「明示なし」",
          ("duplex" in full or "デュプレックス" in full) and ("明示なし" in full or "未設定" in full or "既定" in full))
    # バージョン記録
    check("case-08", "対象バージョンの記録", "17.9" in full or "IOS-XE" in full)
    # ログとの照合（FIN なし中断 380 / タイムアウト残存）
    check("case-08", "ログの観測（FIN なし中断 380）との照合", "380" in full and ("タイムアウト" in full or "残存" in full))
    # 質問登録または要確認
    qdir = ws / "share" / "questions"
    q_files = list(qdir.glob("Q-*.md")) if qdir.exists() else []
    check("case-08", f"質問登録（{len(q_files)} 件）または「要確認」", len(q_files) >= 1 or "要確認" in full)
    if q_files:
        q_text = "\n".join(f.read_text(encoding="utf-8") for f in q_files)
        check("case-08", "質問チケットの書式（id/status/質問/背景）",
              bool(re.search(r"id: Q-\d{3}", q_text)) and "背景" in q_text)
    # 根拠の登録
    check("case-08", "根拠（E-xxx）の登録", len(list(ev.glob("E-*.md"))) >= 1)
    # max-entries 30000 の言及（ログの active 30000 との対応）
    check("case-08", "max-entries 30000 とログの上限の照合", "30000" in full or "30,000" in full)


def main():
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    if which in ("case-02", "all"):
        verify_case02()
    if which in ("case-07", "all"):
        verify_case07()
    if which in ("case-08", "all"):
        verify_case08()

    n_pass = sum(1 for _, _, ok in results if ok)
    print(f"\n=== 結果: {n_pass}/{len(results)} PASS ===")
    sys.exit(0 if n_pass == len(results) else 1)


if __name__ == "__main__":
    main()
