"""案件ごとの作業フォルダの準備と、受付フォーム・資料の扱い。

標準ライブラリだけで動く。項目の定義は、プラグインの docs/intake-form.html に
埋め込まれたJSON（id="intake-form-schema"）を読む。ここでは二重に持たない。
"""
from __future__ import annotations

import json
import re
import secrets
import shutil
import unicodedata
from html.parser import HTMLParser
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
REPO_ROOT = APP_DIR.parent
PLUGIN_DIR = REPO_ROOT / "plugins" / "it-infra-failure-analysis"
RUNS_DIR = APP_DIR / "runs"
AGENTS_TEMPLATE = APP_DIR / "workspace_template" / "AGENTS.md"

FORM_HTML = Path("docs") / "intake-form.html"
SCHEMA_ID = "intake-form-schema"
FORM_COPY = Path("share") / "intake-form.md"

UNKNOWN = "不明"
LINE_JOINER = " ／ "
FIELD_TYPES = ("text", "textarea", "select", "select+text")
TYPES_WITH_OPTIONS = ("select", "select+text")
# 値の中の改行。1行にまとめるので、見出しや別の項目の行を値から作ることはできない
LINE_BREAK_RE = re.compile("\r\n|[\r\n\x0b\x0c\x85  ]")

MAX_MATERIAL_BYTES = 20 * 1024 * 1024
MAX_MATERIALS = 10
MAX_NAME_BYTES = 120
FALLBACK_NAME = "material"

CASE_ID_RE = re.compile(r"[0-9a-f]{32}")

WORKSPACE_DIRS = (
    "materials",
    "workspace-data/extracted",
    "workspace-data/normalized",
    "case/evidence",
    "programs/tests",
    "work",
    "knowledge",
    "scratchpads",
    "share/questions",
    "share/report",
)


class SchemaError(RuntimeError):
    """入力画面の項目定義を読めない。"""


class FormError(ValueError):
    """送られてきた記入内容が、項目定義に合わない。"""


class MaterialError(ValueError):
    """資料を受け取れない。status は返すHTTPの状態コード。"""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


# ---------------------------------------------------------------- 項目定義


class _SchemaExtractor(HTMLParser):
    """id="intake-form-schema" の script 要素の中身を集める。"""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks: list[str] = []
        self._buffer: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        if tag == "script" and dict(attrs).get("id") == SCHEMA_ID:
            self._buffer = []

    def handle_data(self, data):
        if self._buffer is not None:
            self._buffer.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self._buffer is not None:
            self.blocks.append("".join(self._buffer))
            self._buffer = None


def _validate_schema(data) -> None:
    if not isinstance(data, dict) or not isinstance(data.get("title"), str) or not data["title"]:
        raise SchemaError("項目定義に title がない")
    if "form_version" not in data:
        raise SchemaError("項目定義に form_version がない")
    sections = data.get("sections")
    if not isinstance(sections, list) or not sections:
        raise SchemaError("項目定義の sections が空")
    labels: set[str] = set()
    for section in sections:
        if not isinstance(section, dict) or not isinstance(section.get("title"), str) or not section["title"]:
            raise SchemaError("項目定義に、title のないセクションがある")
        fields = section.get("fields")
        if not isinstance(fields, list) or not fields:
            raise SchemaError(f"セクション「{section['title']}」の項目が空")
        for field in fields:
            if not isinstance(field, dict) or not isinstance(field.get("label"), str) or not field["label"]:
                raise SchemaError(f"セクション「{section['title']}」に、label のない項目がある")
            label = field["label"]
            if label in labels:
                raise SchemaError(f"項目「{label}」が重複している")
            labels.add(label)
            if field.get("type") not in FIELD_TYPES:
                raise SchemaError(f"項目「{label}」の type が不正")
            if field["type"] in TYPES_WITH_OPTIONS:
                options = field.get("options")
                if not isinstance(options, list) or not options or not all(isinstance(o, str) and o for o in options):
                    raise SchemaError(f"項目「{label}」の options が不正")


def load_schema(plugin_dir: Path | str | None = None) -> dict:
    """プラグインの入力画面から、項目定義のJSONを取り出す。"""
    path = Path(plugin_dir) / FORM_HTML if plugin_dir is not None else PLUGIN_DIR / FORM_HTML
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise SchemaError(f"入力画面を読み込めない（{path.name}）") from exc
    parser = _SchemaExtractor()
    parser.feed(text)
    parser.close()
    if len(parser.blocks) != 1:
        raise SchemaError(f"項目定義の script 要素が {len(parser.blocks)} 件（1 件であるべき）")
    try:
        data = json.loads(parser.blocks[0])
    except json.JSONDecodeError as exc:
        raise SchemaError("項目定義のJSONが壊れている") from exc
    _validate_schema(data)
    return data


def iter_fields(schema: dict):
    """項目を、画面と同じ並びで返す。"""
    for section in schema["sections"]:
        yield from section["fields"]


# ---------------------------------------------------------------- フォームのMarkdown


def one_line(value: str) -> str:
    """改行を「 ／ 」でつなぎ、1行にする。空行と前後の空白は捨てる。"""
    lines = (line.strip() for line in LINE_BREAK_RE.split(value))
    return LINE_JOINER.join(line for line in lines if line)


def build_form_markdown(schema: dict, answers: dict) -> str:
    """記入内容からフォームのMarkdownを組み立てる。形式は intake-form.html の出力と同じ。"""
    if not isinstance(answers, dict):
        raise FormError("answers は、項目ラベルをキーにしたオブジェクトで送る")
    known = {field["label"] for field in iter_fields(schema)}
    for label, value in answers.items():
        if label not in known:
            raise FormError(f"フォームにない項目がある：{str(label)[:40]}")
        if not isinstance(value, str):
            raise FormError(f"「{label}」の値が文字列でない")

    lines = [f"# {schema['title']}", "", f"form_version: {schema['form_version']}", ""]
    for section in schema["sections"]:
        lines += [f"## {section['title']}", ""]
        for field in section["fields"]:
            value = one_line(answers.get(field["label"], ""))
            if value and field["type"] == "select" and value not in field["options"]:
                raise FormError(f"「{field['label']}」の値が選択肢にない")
            lines.append(f"- {field['label']}: {value or UNKNOWN}")
        lines.append("")
    return "\n".join(lines)


def materials_note(names: list[str]) -> str:
    """最初のメッセージの末尾に添える、資料の案内。資料がなければ空文字。"""
    if not names:
        return ""
    return f"\nmaterials/ に資料 {len(names)} 件（{'、'.join(names)}）を置いた。\n"


# ---------------------------------------------------------------- 作業フォルダ


def new_case_id() -> str:
    """推測されにくい案件ID（16進32文字）。"""
    return secrets.token_hex(16)


def prepare_workspace(
    case_id: str,
    form_markdown: str,
    *,
    runs_dir: Path | str | None = None,
    plugin_dir: Path | str | None = None,
) -> Path:
    """案件の作業フォルダを作り、入口ファイル・スキル・フォームを置く。"""
    if not CASE_ID_RE.fullmatch(case_id):
        raise ValueError("案件IDの形式が正しくない")
    runs = Path(runs_dir) if runs_dir is not None else RUNS_DIR
    plugin = Path(plugin_dir) if plugin_dir is not None else PLUGIN_DIR

    runs.mkdir(parents=True, exist_ok=True)
    root = runs / case_id
    root.mkdir()  # 既にあれば FileExistsError。ほかの案件を上書きしない
    try:
        for rel in WORKSPACE_DIRS:
            (root / rel).mkdir(parents=True, exist_ok=True)
        shutil.copyfile(AGENTS_TEMPLATE, root / "AGENTS.md")
        # skills: を持つエージェントは、スキルを作業フォルダの .agents/skills/ から探す
        shutil.copytree(
            plugin / "skills",
            root / ".agents" / "skills",
            ignore=shutil.ignore_patterns("__pycache__", ".DS_Store"),
        )
        # case/ は統括エージェントが書く場所なので、アプリは share/ へ置く
        (root / FORM_COPY).write_text(form_markdown, encoding="utf-8")
    except Exception:
        shutil.rmtree(root, ignore_errors=True)
        raise
    return root


# ---------------------------------------------------------------- 資料


def _split_ext(name: str) -> tuple[str, str]:
    stem, dot, ext = name.rpartition(".")
    if not dot or not stem or not ext:
        return name, ""
    return stem, "." + ext


def safe_filename(raw: str) -> str:
    """パス成分を取り除き、文字・数字と「._-」だけの名前にする。"""
    name = unicodedata.normalize("NFC", str(raw))
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in name)
    name = re.sub(r"_{2,}", "_", name)
    name = re.sub(r"\.{2,}", ".", name)
    name = name.strip("._-")  # 先頭のドット（隠しファイル、「..」）を残さない
    stem, ext = _split_ext(name)
    ext = ext[:17]
    while stem and len((stem + ext).encode("utf-8")) > MAX_NAME_BYTES:
        stem = stem[:-1]
    return stem + ext if stem else FALLBACK_NAME


def _create_unique(directory: Path, name: str):
    """同名があれば連番を付けて、新しいファイルを作る。既存のファイルは上書きしない。"""
    stem, ext = _split_ext(name)
    for number in range(1, 1000):
        candidate = directory / (name if number == 1 else f"{stem}-{number}{ext}")
        try:
            return candidate, open(candidate, "xb")
        except FileExistsError:
            continue
    raise MaterialError(400, "同じ名前の資料が多すぎる")


def save_material(
    workspace_dir: Path | str,
    raw_name: str,
    stream,
    length: int,
    *,
    max_bytes: int = MAX_MATERIAL_BYTES,
) -> str:
    """stream から length バイトを読み、materials/ に保存する。保存した名前を返す。"""
    if length < 0:
        raise MaterialError(400, "資料の大きさが正しくない")
    if length > max_bytes:
        raise MaterialError(413, "資料が大きすぎる")
    directory = Path(workspace_dir) / "materials"
    path, handle = _create_unique(directory, safe_filename(raw_name))
    complete = False
    try:
        with handle:
            remaining = length
            while remaining > 0:
                chunk = stream.read(min(65536, remaining))
                if not chunk:
                    raise MaterialError(400, "資料の受信が途中で切れた")
                handle.write(chunk)
                remaining -= len(chunk)
        complete = True
    finally:
        if not complete:
            path.unlink(missing_ok=True)
    return path.name
