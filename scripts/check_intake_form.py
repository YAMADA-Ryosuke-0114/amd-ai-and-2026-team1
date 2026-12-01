#!/usr/bin/env python3
"""障害受付フォームの整合チェック

次の3つが同じ内容になっているかを確かめる。
  a. 項目の正本        skills/intake-triage/assets/intake-form.md
  b. コマンドの埋め込み commands/intake.md の「表示するフォーム」直後のコードブロック
  c. 入力画面のスキーマ docs/intake-form.html の id="intake-form-schema" のJSON

使い方: python3 scripts/check_intake_form.py [<plugin_dir>]
デフォルトの対象: <このスクリプトの親>/../plugins/it-infra-failure-analysis
"""
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

FORM_MD = Path("skills/intake-triage/assets/intake-form.md")
COMMAND_MD = Path("commands/intake.md")
FORM_HTML = Path("docs/intake-form.html")

COMMAND_HEADING = "表示するフォーム"
SCHEMA_ID = "intake-form-schema"
SCHEMA_TYPE = "application/json"
FIELD_TYPES = ("text", "textarea", "select", "select+text")
TYPES_WITH_OPTIONS = ("select", "select+text")

TITLE_RE = re.compile(r"^#\s+(.+?)\s*$")
SECTION_RE = re.compile(r"^##\s+(.+?)\s*$")
# 「- ラベル:」「- ラベル: 値」。ラベルは、行末または空白が続く最初のコロンまで
FIELD_RE = re.compile(r"^-\s+(.+?):(?:\s.*)?$")
VERSION_RE = re.compile(r"^form_version:\s*(\S+)\s*$")
HEADING_RE = re.compile(r"^#{1,6}\s+(.+?)\s*$")
FENCE_RE = re.compile(r"^(`{3,}|~{3,})")
EXTERNAL_RE = re.compile(r"https?://", re.IGNORECASE)
PROTOCOL_RELATIVE_RE = re.compile(r"""\b(?:src|href|action)\s*=\s*["']?//""", re.IGNORECASE)

failures = []
warnings = []


def read_text(path: Path, name: str):
    """ファイルを読む。読めない、または空の場合は誤りを記録して None を返す。"""
    if not path.is_file():
        failures.append(f"{name}: ファイルが存在しない（{path}）")
        return None
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        failures.append(f"{name}: 読み込めない（{e}）")
        return None
    if not text.strip():
        failures.append(f"{name}: 中身が空")
        return None
    return text


def parse_form_text(text: str, name: str):
    """Markdownのフォーム本文から、題名・form_version・セクションと項目ラベルを取り出す。"""
    title = None
    versions = []
    sections = []
    for line_no, line in enumerate(text.split("\n"), 1):
        m = SECTION_RE.match(line)
        if m:
            sections.append({"title": m.group(1), "labels": []})
            continue
        m = TITLE_RE.match(line)
        if m:
            if title is None:
                title = m.group(1)
            else:
                failures.append(f"{name}: 題名（# の行）が2つ以上ある（{line_no} 行目）")
            continue
        m = VERSION_RE.match(line)
        if m:
            versions.append(m.group(1))
            continue
        m = FIELD_RE.match(line)
        if m:
            if sections:
                sections[-1]["labels"].append(m.group(1))
            else:
                failures.append(f"{name}: 項目「{m.group(1)}」がセクションの前にある（{line_no} 行目）")

    if title is None:
        failures.append(f"{name}: 題名（# の行）がない")
    if len(versions) != 1:
        failures.append(f"{name}: form_version の行が {len(versions)} 件（1 件であるべき）")
    if not sections:
        failures.append(f"{name}: セクション（## の行）が 0 件")
    for section in sections:
        if not section["labels"]:
            failures.append(f"{name}: セクション「{section['title']}」の項目が 0 件")

    return {
        "title": title,
        "version": versions[0] if len(versions) == 1 else None,
        "sections": sections,
    }


def extract_command_form(text: str, name: str):
    """「表示するフォーム」の見出し直後にあるコードブロックの中身を返す。"""
    lines = text.split("\n")
    start = None
    for i, line in enumerate(lines):
        m = HEADING_RE.match(line)
        if m and m.group(1) == COMMAND_HEADING:
            start = i + 1
            break
    if start is None:
        failures.append(f"{name}: 見出し「{COMMAND_HEADING}」がない")
        return None

    i = start
    while i < len(lines) and not lines[i].strip():
        i += 1
    m = FENCE_RE.match(lines[i]) if i < len(lines) else None
    if not m:
        failures.append(f"{name}: 見出し「{COMMAND_HEADING}」の直後にコードブロックがない")
        return None

    fence = m.group(1)
    body = []
    for line in lines[i + 1:]:
        stripped = line.strip()
        if stripped and set(stripped) == {fence[0]} and len(stripped) >= len(fence):
            if not "\n".join(body).strip():
                failures.append(f"{name}: 「{COMMAND_HEADING}」のコードブロックが空")
                return None
            return "\n".join(body)
        body.append(line)
    failures.append(f"{name}: 「{COMMAND_HEADING}」のコードブロックが閉じていない")
    return None


def body_lines(text: str):
    """末尾の空行だけを除いた行のリスト。"""
    lines = text.split("\n")
    while lines and lines[-1] == "":
        lines.pop()
    return lines


def show(line):
    return "（行なし）" if line is None else f"「{line}」"


def compare_bodies(base_text: str, other_text: str, base_name: str, other_name: str):
    """フォーム本文（説明文を含む）が完全一致しているかを確かめる。"""
    base = body_lines(base_text)
    other = body_lines(other_text)
    if base == other:
        return
    n_diff = 0
    first = None
    for i in range(max(len(base), len(other))):
        b = base[i] if i < len(base) else None
        o = other[i] if i < len(other) else None
        if b != o:
            n_diff += 1
            if first is None:
                first = (i + 1, b, o)
    line_no, b, o = first
    failures.append(
        f"{other_name}: フォーム本文が {base_name} と一致しない"
        f"（違う行 {n_diff} 件。最初はフォームの {line_no} 行目）: "
        f"{base_name} は{show(b)}、こちらは{show(o)}"
    )


class SchemaExtractor(HTMLParser):
    """id="intake-form-schema" の script 要素の中身を集める。"""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks = []  # (type 属性, 中身)
        self._buffer = None
        self._type = None

    def handle_starttag(self, tag, attrs):
        if tag == "script" and dict(attrs).get("id") == SCHEMA_ID:
            self._buffer = []
            self._type = dict(attrs).get("type")

    def handle_data(self, data):
        if self._buffer is not None:
            self._buffer.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self._buffer is not None:
            self.blocks.append((self._type, "".join(self._buffer)))
            self._buffer = None


def load_schema(text: str, name: str):
    """HTMLからスキーマのJSONを取り出し、形を確かめる。壊れていれば None を返す。"""
    parser = SchemaExtractor()
    parser.feed(text)
    parser.close()
    if len(parser.blocks) != 1:
        failures.append(f"{name}: id=\"{SCHEMA_ID}\" の script 要素が {len(parser.blocks)} 件（1 件であるべき）")
        return None
    script_type, raw = parser.blocks[0]
    if script_type != SCHEMA_TYPE:
        failures.append(f"{name}: スキーマの script 要素の type が \"{SCHEMA_TYPE}\" でない（{script_type!r}）")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        failures.append(f"{name}: スキーマのJSONが壊れている（JSON内の {e.lineno} 行目 {e.colno} 文字目: {e.msg}）")
        return None

    if not isinstance(data, dict):
        failures.append(f"{name}: スキーマの最上位がオブジェクトでない")
        return None

    title = data.get("title")
    if not isinstance(title, str) or not title:
        failures.append(f"{name}: スキーマに title がない")
        title = None

    version = None
    if "form_version" not in data:
        failures.append(f"{name}: スキーマに form_version がない")
    else:
        version = str(data["form_version"])

    raw_sections = data.get("sections")
    if not isinstance(raw_sections, list) or not raw_sections:
        failures.append(f"{name}: スキーマの sections が 0 件、または配列でない")
        return None

    sections = []
    for s_no, raw_section in enumerate(raw_sections, 1):
        if not isinstance(raw_section, dict) or not isinstance(raw_section.get("title"), str) or not raw_section.get("title"):
            failures.append(f"{name}: sections の {s_no} 件目に title がない")
            continue
        s_title = raw_section["title"]
        section = {"title": s_title, "labels": []}
        sections.append(section)

        raw_fields = raw_section.get("fields")
        if not isinstance(raw_fields, list) or not raw_fields:
            failures.append(f"{name}: セクション「{s_title}」の fields が 0 件、または配列でない")
            continue
        for f_no, raw_field in enumerate(raw_fields, 1):
            if not isinstance(raw_field, dict) or not isinstance(raw_field.get("label"), str) or not raw_field.get("label"):
                failures.append(f"{name}: セクション「{s_title}」の {f_no} 件目の項目に label がない")
                continue
            label = raw_field["label"]
            section["labels"].append(label)
            where = f"{name}: 「{s_title}」の項目「{label}」"

            f_type = raw_field.get("type")
            if f_type not in FIELD_TYPES:
                failures.append(f"{where}の type が不正（{f_type!r}）。{' / '.join(FIELD_TYPES)} のいずれか")
                continue
            options = raw_field.get("options")
            if f_type in TYPES_WITH_OPTIONS:
                if not isinstance(options, list) or not options:
                    failures.append(f"{where}（{f_type}）に options がない、または空")
                elif not all(isinstance(o, str) and o.strip() for o in options):
                    failures.append(f"{where}（{f_type}）の options に空の値、または文字列でない値がある")
                elif len(set(options)) != len(options):
                    failures.append(f"{where}（{f_type}）の options に重複がある")
            elif options is not None:
                warnings.append(f"{where}（{f_type}）に options があるが、使われない")

    return {"title": title, "version": version, "sections": sections}


def check_external_refs(text: str, name: str):
    """HTMLに外部参照（http:// / https:// / プロトコル省略の //）がないことを確かめる。"""
    for line_no, line in enumerate(text.split("\n"), 1):
        m = EXTERNAL_RE.search(line) or PROTOCOL_RELATIVE_RE.search(line)
        if m:
            ctx = line[max(0, m.start() - 20):m.end() + 40].strip()
            failures.append(f"{name}: 外部参照がある（{line_no} 行目）: …{ctx}…")


def compare_lists(kind: str, base, other, base_name: str, other_name: str):
    """並びつきのリストを比べ、足りない・余分・順序違いを記録する。"""
    missing = [x for x in base if x not in other]
    extra = [x for x in other if x not in base]
    for x in missing:
        failures.append(f"{other_name}: {kind}「{x}」がない（{base_name} にはある）")
    for x in extra:
        failures.append(f"{other_name}: {kind}「{x}」は {base_name} にない")
    if missing or extra or base == other:
        return
    for i, (b, o) in enumerate(zip(base, other), 1):
        if b != o:
            failures.append(f"{other_name}: {kind}の並びが違う（{i} 番目）: {base_name} は「{b}」、こちらは「{o}」")
            return
    failures.append(f"{other_name}: {kind}の数が違う（重複の可能性）: {base_name} は {len(base)} 件、こちらは {len(other)} 件")


def compare_forms(base, other, base_name: str, other_name: str):
    """題名・form_version・セクション名の並び・項目ラベルの並びを比べる。"""
    if base["title"] != other["title"]:
        failures.append(f"{other_name}: 題名が違う: {base_name} は{show(base['title'])}、こちらは{show(other['title'])}")
    if base["version"] != other["version"]:
        failures.append(
            f"{other_name}: form_version が違う: {base_name} は {base['version']}、こちらは {other['version']}"
        )

    base_titles = [s["title"] for s in base["sections"]]
    other_titles = [s["title"] for s in other["sections"]]
    compare_lists("セクション", base_titles, other_titles, base_name, other_name)

    other_by_title = {}
    for section in other["sections"]:
        other_by_title.setdefault(section["title"], section)
    for section in base["sections"]:
        counterpart = other_by_title.get(section["title"])
        if counterpart is None:
            continue  # セクションが無いこと自体は上で記録済み
        kind = f"「{section['title']}」の項目"
        compare_lists(kind, section["labels"], counterpart["labels"], base_name, other_name)


def main():
    here = Path(__file__).resolve().parent
    plugin_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else here.parent / "plugins" / "it-infra-failure-analysis"

    form_name = FORM_MD.as_posix()
    command_name = COMMAND_MD.as_posix()
    html_name = FORM_HTML.as_posix()

    form_text = read_text(plugin_dir / FORM_MD, form_name)
    command_text = read_text(plugin_dir / COMMAND_MD, command_name)
    html_text = read_text(plugin_dir / FORM_HTML, html_name)

    forms = []  # (名前, 取り出した内容)。先頭を比較の基準にする

    if form_text is not None:
        forms.append((form_name, parse_form_text(form_text, form_name)))

    embedded = extract_command_form(command_text, command_name) if command_text is not None else None
    if embedded is not None:
        forms.append((command_name, parse_form_text(embedded, command_name)))
        if form_text is not None:
            compare_bodies(form_text, embedded, form_name, command_name)

    if html_text is not None:
        check_external_refs(html_text, html_name)
        schema = load_schema(html_text, html_name)
        if schema is not None:
            forms.append((html_name, schema))

    if forms:
        base_name, base = forms[0]
        for other_name, other in forms[1:]:
            compare_forms(base, other, base_name, other_name)

    # 3つそろわずに「誤り 0 件」になることを防ぐ
    if len(forms) != 3 and not failures:
        failures.append(f"比較できたのは {len(forms)} 件（3 件であるべき）")

    print(f"対象: {plugin_dir}")
    for name, form in forms:
        n_fields = sum(len(s["labels"]) for s in form["sections"])
        print(f"- {name}: セクション {len(form['sections'])} 件 / 項目 {n_fields} 件 / form_version {form['version']}")
    print(f"- 誤り: {len(failures)} 件 / 警告: {len(warnings)} 件\n")
    for f in failures:
        print(f"  [FAIL] {f}")
    for w in warnings:
        print(f"  [WARN] {w}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
