#!/usr/bin/env python3
"""Tier 0: スキル静的チェック（テスト計画 §3 に基づく）

使い方: python3 scripts/check_skills.py [<skills_dir>]
デフォルトの対象: <このスクリプトの親>/../plugins/it-infra-failure-analysis/skills
"""
import re
import sys
import unicodedata
from pathlib import Path

EXPECTED_SKILLS = {
    "intake-triage", "customer-intake-ux", "clarifying-questions",
    "context-extraction", "workspace-conventions", "material-ingestion", "material-profiling",
    "log-analysis", "tool-development", "timeline-correlation",
    "hypothesis-verification", "config-review", "knowledge-lookup",
    "reporting", "domain-network",
}

# RFC5737 / RFC1918 / リンクローカルのみ許可（テスト計画 0-6）
IP_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
ALLOWED_IP_PREFIXES = (
    "203.0.113.", "198.51.100.", "192.0.2.", "198.18.0.", "198.19.0.",
    "10.", "172.16.", "172.17.", "172.18.", "172.19.", "172.20.",
    "172.21.", "172.22.", "172.23.", "172.24.", "172.25.", "172.26.",
    "172.27.", "172.28.", "172.29.", "172.30.", "172.31.", "192.168.",
    "169.254.", "127.", "0.0.0.", "255.255.255.255", "1.1.1.",
)
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
ID_RE = re.compile(r"\b([M|E|H|Q|D])-(\d{3})\b")
BAD_ID_RE = re.compile(r"\b[M|E|H|Q|D]-\d{1,2}\b|\b[M|E|H|Q|D]-\d{4,}\b")
LINE_LIMIT = 300

failures = []
warnings = []


def check(skill_dir: Path):
    name = skill_dir.name
    skill_file = skill_dir / "SKILL.md"

    # 0-1 必須構造
    if not skill_file.exists():
        failures.append(f"{name}: SKILL.md が存在しない")
        return
    text = skill_file.read_text(encoding="utf-8")

    # frontmatter
    m = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    if not m:
        failures.append(f"{name}: frontmatter がない")
        return
    fm = m.group(1)
    if not re.search(r"^name:\s*\S+", fm, re.MULTILINE):
        failures.append(f"{name}: frontmatter に name がない")
    if not re.search(r"^description:\s*\S+", fm, re.MULTILINE):
        failures.append(f"{name}: frontmatter に description がない")

    # 0-2 命名規約
    if name not in EXPECTED_SKILLS:
        failures.append(f"{name}: 設計書 §3 のスキル一覧にない名前")
    if re.search(r"^name:\s*(\S+)", fm, re.MULTILINE):
        fm_name = re.search(r"^name:\s*(\S+)", fm, re.MULTILINE).group(1)
        if fm_name != name:
            failures.append(f"{name}: frontmatter name('{fm_name}')がディレクトリ名と不一致")
    if not re.fullmatch(r"[a-z][a-z0-9-]*", name):
        failures.append(f"{name}: kebab-case 命名規約違反")

    # 0-3 記述規約（誰が実行するかを書いていない）
    # 「〜エージェントが読む」「本スキルの担当者」等の定義は許容し、
    # サブエージェント定義そのものを書いていないかだけ見る
    # 「サブエージェントへ返す形式」のような返却形式の見出しは許容する
    if re.search(r"^#{1,2}\s*サブエージェント(?!へ返す)", text, re.MULTILINE):
        failures.append(f"{name}: サブエージェント定義（Who）が含まれている。スキルは How のみ")

    # 0-4 相互リンク（SKILL.md から参照する同階層ファイル）
    body_no_fm = text[m.end():]
    # 他スキルへの参照（../<skill>/references/...）も含めて解決する
    for ref in re.findall(r"(?:\.\./[\w-]+/)?references/[\w./-]+", body_no_fm):
        target = skill_dir / ref
        if not target.exists():
            failures.append(f"{name}: 参照ファイルが存在しない: {ref}")

    # 0-5 ID 規約の整合（3 桁)
    for bad in BAD_ID_RE.findall(text):
        # 例示的な ID 以外の記述があれば指摘。見つかった箇所を文脈付きで
        idx = text.find(bad)
        ctx = text[max(0, idx-30):idx+30].replace("\n", " ")
        failures.append(f"{name}: ID が 3 桁規約に合わない: '{bad}' …{ctx}")

    # 0-6 機密パターン
    for ip in set(IP_RE.findall(text)):
        if not ip.startswith(ALLOWED_IP_PREFIXES):
            failures.append(f"{name}: 許可リスト外の IP: {ip}")
    for email in set(EMAIL_RE.findall(text)):
        if "example" in email or "xxx" in email:
            continue
        failures.append(f"{name}: 実在風のメールアドレス: {email}")

    # 0-7 文字コード
    raw = skill_file.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        failures.append(f"{name}: BOM 付き UTF-8")
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        failures.append(f"{name}: UTF-8 に encode できない文字")
    if b"\r\n" in raw:
        failures.append(f"{name}: CRLF 改行（LF に統一）")

    # 0-8 冗長性
    n_lines = text.count("\n") + 1
    if n_lines > LINE_LIMIT:
        warnings.append(f"{name}: {n_lines} 行（上限 {LINE_LIMIT}）。references/ への分離を検討")

    # 制御文字・Unicode 正規化の異常
    for ch in text:
        if unicodedata.category(ch) in ("Cc",) and ch not in "\n\t":
            failures.append(f"{name}: 制御文字 {repr(ch)}")
            break


def main():
    here = Path(__file__).resolve().parent
    skills_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else here.parent / "plugins" / "it-infra-failure-analysis" / "skills"

    dirs = sorted(d for d in skills_dir.iterdir() if d.is_dir())
    actual = {d.name for d in dirs}
    for missing in EXPECTED_SKILLS - actual:
        failures.append(f"{missing}: スキルディレクトリが存在しない")
    for extra in actual - EXPECTED_SKILLS:
        warnings.append(f"{extra}: 想定外のディレクトリ")

    for d in dirs:
        check(d)

    print(f"対象: {skills_dir}（{len(dirs)} スキル）")
    print(f"- 誤り: {len(failures)} 件 / 警告: {len(warnings)} 件\n")
    for f in failures:
        print(f"  [FAIL] {f}")
    for w in warnings:
        print(f"  [WARN] {w}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
