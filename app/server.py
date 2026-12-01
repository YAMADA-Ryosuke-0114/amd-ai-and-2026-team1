#!/usr/bin/env python3
"""障害受付フォームから解析を始め、経過を同じ画面で読むためのサーバー。

手元のMacで動かすデモ用。認証はないので、既定では 127.0.0.1 だけで待ち受ける。

使い方（リポジトリのルートで）:
    python3 app/server.py [--host 127.0.0.1] [--port 8787] [--mode auto|practice|openhands]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import engines
import workspace

STATIC_DIR = (Path(__file__).resolve().parent / "static").resolve()
CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
}
JSON_TYPE = "application/json; charset=utf-8"
CSP = "default-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'; object-src 'none'"

FORM_VERSION = 2
MAX_JSON_BYTES = 1024 * 1024
DRAIN_LIMIT = 64 * 1024 * 1024  # 断る要求の本文を、応答の前に読み捨てる上限
KEEPALIVE_SECONDS = 15.0
LOOPBACK_HOSTS = ("127.0.0.1", "localhost")

CASE_PATH_RE = re.compile(r"/api/cases/([0-9a-f]{32})/(materials|start|messages|events)")

ERROR_TEXTS = {
    400: "要求の形式が正しくない",
    404: "見つからない",
    408: "要求の受信が時間切れになった",
    411: "Content-Length が必要",
    413: "要求が大きすぎる",
    414: "URLが長すぎる",
    431: "ヘッダーが大きすぎる",
    501: "この方法の要求には対応していない",
}


class ModeError(RuntimeError):
    """指定されたモードで起動できない。"""


def _size_label(size: int) -> str:
    mib = 1024 * 1024
    return f"{size // mib}MB" if size % mib == 0 else f"{size}バイト"


# ---------------------------------------------------------------- 案件


class Case:
    """1件の受付。出来事の一覧をメモリに持つ。"""

    def __init__(self, case_id: str, workspace_dir: Path, form_markdown: str):
        self.id = case_id
        self.workspace = workspace_dir
        self.form_markdown = form_markdown
        self.lock = threading.Lock()  # started / materials / pending_uploads を守る
        self.started = False
        self.materials: list[str] = []
        self.pending_uploads = 0
        self.engine = None
        self._events: list[dict] = []
        self._cond = threading.Condition()

    def add_event(self, event: dict) -> None:
        with self._cond:
            self._events.append(event)
            self._cond.notify_all()

    def events_after(self, last_seq: int, timeout: float) -> list[dict]:
        """last_seq より後の出来事を返す。無ければ timeout 秒まで待つ。"""
        with self._cond:
            if not self._events or self._events[-1]["seq"] <= last_seq:
                self._cond.wait(timeout)
            return [event for event in self._events if event["seq"] > last_seq]


class App:
    """サーバー全体の設定と、案件の一覧。"""

    def __init__(
        self,
        mode: str = "practice",
        *,
        model: str | None = None,
        runs_dir: Path | str | None = None,
        plugin_dir: Path | str | None = None,
        practice_interval: float = 0.8,
        llm=None,
        quiet: bool = False,
        max_material_bytes: int = workspace.MAX_MATERIAL_BYTES,
        max_materials: int = workspace.MAX_MATERIALS,
        keepalive_seconds: float = KEEPALIVE_SECONDS,
    ):
        if mode not in ("practice", "openhands"):
            raise ValueError("mode は practice か openhands")
        self.mode = mode
        self.model = model if mode == "openhands" else None
        self.runs_dir = Path(runs_dir) if runs_dir is not None else workspace.RUNS_DIR
        self.plugin_dir = Path(plugin_dir) if plugin_dir is not None else workspace.PLUGIN_DIR
        self.practice_interval = practice_interval
        self.llm = llm
        self.quiet = quiet
        self.max_material_bytes = max_material_bytes
        self.max_materials = max_materials
        self.keepalive_seconds = keepalive_seconds
        self.closing = threading.Event()
        self._lock = threading.Lock()
        self._cases: dict[str, Case] = {}

    def get_case(self, case_id: str) -> Case | None:
        with self._lock:
            return self._cases.get(case_id)

    def create_case(self, answers: dict) -> Case:
        schema = workspace.load_schema(self.plugin_dir)
        markdown = workspace.build_form_markdown(schema, answers)
        case_id = workspace.new_case_id()
        root = workspace.prepare_workspace(case_id, markdown, runs_dir=self.runs_dir, plugin_dir=self.plugin_dir)
        case = Case(case_id, root, markdown)
        if self.mode == "openhands":
            case.engine = engines.OpenHandsEngine(
                case.add_event, workspace_dir=root, plugin_dir=self.plugin_dir, llm=self.llm
            )
        else:
            case.engine = engines.PracticeEngine(case.add_event, interval=self.practice_interval)
        with self._lock:
            self._cases[case_id] = case
        return case

    def close(self) -> None:
        self.closing.set()
        with self._lock:
            cases = list(self._cases.values())
        for case in cases:
            case.engine.close()


# ---------------------------------------------------------------- HTTP


class _BodyReader:
    """要求の本文を読む口。読んだ分だけ、ハンドラーが覚えている残り量を減らす。"""

    def __init__(self, handler: "Handler"):
        self._handler = handler

    def read(self, size: int) -> bytes:
        size = min(size, self._handler._body_remaining)
        if size <= 0:
            return b""
        data = self._handler.rfile.read(size)
        self._handler._body_remaining -= len(data)
        return data


class Handler(BaseHTTPRequestHandler):
    # 既定の HTTP/1.0 のまま使う（1つの要求ごとに接続を閉じる。SSE も接続を閉じるまで流す）
    server_version = "IncidentIntake"
    sys_version = ""
    timeout = 120  # 止まった接続で、スレッドを抱え続けない

    _body_remaining = 0

    @property
    def app(self) -> App:
        return self.server.app

    def log_message(self, format, *args):  # noqa: A002 - 親クラスの引数名に合わせる
        if not self.app.quiet:
            super().log_message(format, *args)

    # --- 応答

    def _drain_body(self) -> None:
        """読んでいない本文を読み捨てる。読み残したまま閉じると、応答が相手へ届かないことがある。"""
        remaining = self._body_remaining
        self._body_remaining = 0
        if remaining <= 0 or remaining > DRAIN_LIMIT:
            return
        try:
            while remaining > 0:
                chunk = self.rfile.read(min(65536, remaining))
                if not chunk:
                    return
                remaining -= len(chunk)
        except OSError:
            return

    def _common_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self._drain_body()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self._common_headers()
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status: int, data) -> None:
        self._send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"), JSON_TYPE)

    def _error(self, status: int, message: str) -> None:
        self._send_json(status, {"error": message})

    def send_error(self, code, message=None, explain=None):
        """親クラスが出す誤り（壊れた要求、未対応のメソッドなど）も、同じJSONの形で返す。"""
        self.close_connection = True
        try:
            self._error(int(code), ERROR_TEXTS.get(int(code), "要求を処理できない"))
        except OSError:
            pass

    # --- 入口

    def do_GET(self):
        self._dispatch(self._route_get)

    def do_POST(self):
        self._dispatch(self._route_post)

    def _dispatch(self, route) -> None:
        self._body_remaining = 0
        try:
            route()
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True
        except Exception:
            traceback.print_exc()
            try:
                self._error(500, "サーバーの中で失敗した")
            except OSError:
                pass

    def _host(self) -> str:
        return (self.headers.get("Host") or "").strip().lower()

    def _check_host(self) -> bool:
        """ループバックで待ち受けているときは、Host が自分のアドレスである要求だけを受ける。"""
        allowed = self.server.allowed_hosts
        if allowed is None or self._host() in allowed:
            return True
        self._error(403, "このアドレスからは使えない")
        return False

    def _check_origin(self) -> bool:
        origin = self.headers.get("Origin")
        if origin is None:
            return True
        host = self._host()
        if host and origin.strip().lower() == f"http://{host}":
            return True
        self._error(403, "別のサイトからの要求は受け付けない")
        return False

    # --- GET

    def _route_get(self) -> None:
        if not self._check_host():
            return
        parts = urlsplit(self.path)
        path = parts.path
        if path in ("/", "/index.html"):
            self._send_static("index.html")
        elif path.startswith("/static/"):
            self._send_static(path[len("/static/"):])
        elif path == "/api/config":
            self._send_json(200, {"mode": self.app.mode, "model": self.app.model, "form_version": FORM_VERSION})
        elif path == "/api/schema":
            try:
                schema = workspace.load_schema(self.app.plugin_dir)
            except workspace.SchemaError:
                self._error(500, "フォームの項目定義を読み込めない")
                return
            self._send_json(200, schema)
        else:
            match = CASE_PATH_RE.fullmatch(path)
            if match and match.group(2) == "events":
                self._stream_events(match.group(1), parts.query)
            elif match:
                self._error(405, "この方法の要求には対応していない")
            else:
                self._error(404, "見つからない")

    def _send_static(self, rel: str) -> None:
        rel = unquote(rel)
        segments = rel.split("/")
        # 空の成分、「.」「..」、隠しファイル、逆スラッシュを含む要求は、配る場所の外へ出るので断る
        if "\x00" in rel or "\\" in rel or any(not s or s.startswith(".") for s in segments):
            self._error(403, "この場所は読めない")
            return
        target = (STATIC_DIR / rel).resolve()
        if not target.is_relative_to(STATIC_DIR):
            self._error(403, "この場所は読めない")
            return
        content_type = CONTENT_TYPES.get(target.suffix.lower())
        if content_type is None or not target.is_file():
            self._error(404, "見つからない")
            return
        self._send(200, target.read_bytes(), content_type)

    def _last_event_id(self, query: str) -> int:
        """再接続の位置。Last-Event-ID ヘッダーを優先し、無ければ ?after= を使う。"""
        candidates = [self.headers.get("Last-Event-ID")]
        candidates += parse_qs(query).get("after", [])
        for value in candidates:
            if value is not None and value.strip().isdigit():
                return int(value.strip())
        return 0

    def _stream_events(self, case_id: str, query: str) -> None:
        case = self.app.get_case(case_id)
        if case is None:
            self._error(404, "案件が見つからない")
            return
        last = self._last_event_id(query)
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Connection", "close")
        self.send_header("X-Accel-Buffering", "no")
        self._common_headers()
        self.end_headers()
        try:
            self.wfile.write(b"retry: 2000\n\n")
            while not self.app.closing.is_set():
                events = case.events_after(last, self.app.keepalive_seconds)
                if events:
                    last = events[-1]["seq"]
                    payload = "".join(
                        f"id: {event['seq']}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n" for event in events
                    )
                else:
                    payload = ": keep-alive\n\n"  # 接続を保つためのコメント行
                self.wfile.write(payload.encode("utf-8"))
                self.wfile.flush()
        except OSError:
            return  # 相手が接続を閉じた

    # --- POST

    def _route_post(self) -> None:
        if self.headers.get("Transfer-Encoding"):
            self.close_connection = True
            self._error(411, "Content-Length が必要")
            return
        raw_length = self.headers.get("Content-Length")
        length: int | None = None
        if raw_length is not None:
            if not raw_length.strip().isdigit():
                self.close_connection = True
                self._error(400, "Content-Length が正しくない")
                return
            length = int(raw_length.strip())
            self._body_remaining = length

        if not self._check_host() or not self._check_origin():
            return

        path = urlsplit(self.path).path
        if path == "/api/cases":
            self._create_case(length)
            return
        match = CASE_PATH_RE.fullmatch(path)
        if not match:
            self._error(404, "見つからない")
            return
        case = self.app.get_case(match.group(1))
        if case is None:
            self._error(404, "案件が見つからない")
            return
        action = match.group(2)
        if action == "materials":
            self._add_material(case, length)
        elif action == "start":
            self._start_case(case)
        elif action == "messages":
            self._add_message(case, length)
        else:
            self._error(405, "この方法の要求には対応していない")

    def _read_json(self, length: int | None) -> dict | None:
        """本文をJSONのオブジェクトとして読む。読めなければ誤りを返して None。"""
        if length is None:
            self._error(411, "Content-Length が必要")
            return None
        if length > MAX_JSON_BYTES:
            self._error(413, "本文が大きすぎる（1MBまで）")
            return None
        raw = _BodyReader(self).read(length)
        if len(raw) != length:
            self._error(400, "本文の受信が途中で切れた")
            return None
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError, RecursionError):
            self._error(400, "本文をJSONとして読めない")
            return None
        if not isinstance(data, dict):
            self._error(400, "本文は、JSONのオブジェクトで送る")
            return None
        return data

    def _create_case(self, length: int | None) -> None:
        data = self._read_json(length)
        if data is None:
            return
        answers = data.get("answers")
        if not isinstance(answers, dict):
            self._error(400, "answers がない")
            return
        try:
            case = self.app.create_case(answers)
        except workspace.FormError as exc:
            self._error(400, str(exc))
            return
        except workspace.SchemaError:
            self._error(500, "フォームの項目定義を読み込めない")
            return
        except OSError:
            traceback.print_exc()
            self._error(500, "作業フォルダを作れない")
            return
        self._send_json(201, {"case_id": case.id})

    def _add_material(self, case: Case, length: int | None) -> None:
        if length is None:
            self._error(411, "Content-Length が必要")
            return
        raw_name = self.headers.get("X-Filename")
        if not raw_name or not raw_name.strip():
            self._error(400, "X-Filename ヘッダーにファイル名がない")
            return
        try:
            name = unquote(raw_name.strip(), encoding="utf-8", errors="strict")
        except UnicodeDecodeError:
            self._error(400, "ファイル名を読めない（URLエンコードしたUTF-8で送る）")
            return
        max_bytes = self.app.max_material_bytes
        if length > max_bytes:
            self._error(413, f"資料が大きすぎる（1件あたり{_size_label(max_bytes)}まで）")
            return

        refusal = None
        with case.lock:
            if case.started:
                refusal = (409, "解析を始めた後は、資料を追加できない")
            elif len(case.materials) + case.pending_uploads >= self.app.max_materials:
                refusal = (400, f"資料は、1案件あたり{self.app.max_materials}件まで")
            else:
                case.pending_uploads += 1
        if refusal:
            self._error(*refusal)
            return

        saved = None
        failure = None
        try:
            saved = workspace.save_material(case.workspace, name, _BodyReader(self), length, max_bytes=max_bytes)
        except workspace.MaterialError as exc:
            failure = (exc.status, str(exc))
        except OSError:
            traceback.print_exc()
            failure = (500, "資料を保存できない")
        finally:
            with case.lock:
                case.pending_uploads -= 1
                if saved is not None:
                    case.materials.append(saved)
                count = len(case.materials)
        if failure:
            self._error(*failure)
            return
        self._send_json(201, {"name": saved, "size": length, "count": count})

    def _start_case(self, case: Case) -> None:
        refusal = None
        with case.lock:
            if case.started:
                refusal = "この案件は、既に解析を始めている"
            elif case.pending_uploads:
                refusal = "資料の受け取りが終わっていない"
            else:
                case.started = True
                names = list(case.materials)
        if refusal:
            self._error(409, refusal)
            return
        try:
            case.engine.start(case.form_markdown + workspace.materials_note(names))
        except engines.EngineBusy as exc:
            self._error(409, str(exc))
            return
        self._send_json(200, {"ok": True})

    def _add_message(self, case: Case, length: int | None) -> None:
        data = self._read_json(length)
        if data is None:
            return
        text = data.get("text")
        if not isinstance(text, str) or not text.strip():
            self._error(400, "text に返信の内容がない")
            return
        try:
            case.engine.send(text.strip())
        except engines.EngineBusy as exc:
            self._error(409, str(exc))
            return
        self._send_json(200, {"ok": True})


class IntakeServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address: tuple[str, int], app: App):
        super().__init__(address, Handler)
        self.app = app
        port = self.server_address[1]
        # ループバックで待ち受けるときは、Host が自分のアドレスの要求だけを受ける
        # （別のサイトが、名前解決を使ってこのサーバーへ要求を送ることを防ぐ）
        if address[0] in LOOPBACK_HOSTS:
            names = ("127.0.0.1", "localhost", "[::1]")
            self.allowed_hosts = {f"{name}:{port}" for name in names}
            if port == 80:
                self.allowed_hosts.update(names)
        else:
            self.allowed_hosts = None


def make_server(app: App, host: str = "127.0.0.1", port: int = 8787) -> IntakeServer:
    return IntakeServer((host, port), app)


# ---------------------------------------------------------------- 起動


def resolve_mode(requested: str, env) -> tuple[str, str]:
    """起動するモードを決める。戻り値は (モード, 標準エラーへ出す補足。無ければ空文字)。"""
    if requested == "practice":
        return "practice", ""
    has_key = bool(env.get("LLM_API_KEY"))

    if requested == "auto":
        if not has_key:
            return "practice", ""
        available, reason = engines.openhands_available()
        if not available:
            return "practice", f"補足: LLM_API_KEY はあるが、{reason}。練習モードで起動する。"
        mode = "openhands"
    else:
        if not has_key:
            raise ModeError("--mode openhands には、環境変数 LLM_API_KEY が必要。")
        available, reason = engines.openhands_available()
        if not available:
            raise ModeError(f"--mode openhands を使えない。{reason}。")
        mode = "openhands"

    if not (env.get("LLM_MODEL") or "").strip():
        raise ModeError(
            "環境変数 LLM_MODEL が設定されていない。使うモデル名を設定するか、--mode practice で起動する。"
        )
    return mode, ""


def main(argv: list[str] | None = None, env=None) -> int:
    env = os.environ if env is None else env
    parser = argparse.ArgumentParser(description="障害受付フォームから解析を始め、経過を同じ画面で読む")
    parser.add_argument("--host", default="127.0.0.1", help="待ち受けるアドレス（既定 127.0.0.1）")
    parser.add_argument("--port", type=int, default=8787, help="待ち受けるポート（既定 8787）")
    parser.add_argument("--mode", choices=("auto", "practice", "openhands"), default="auto", help="解析のモード（既定 auto）")
    args = parser.parse_args(argv)

    try:
        mode, note = resolve_mode(args.mode, env)
    except ModeError as exc:
        print(f"起動できない: {exc}", file=sys.stderr)
        return 1
    if note:
        print(note, file=sys.stderr)

    try:
        workspace.load_schema()
    except workspace.SchemaError as exc:
        print(f"起動できない: {exc}", file=sys.stderr)
        return 1

    if args.host not in LOOPBACK_HOSTS:
        print(
            "警告: このアプリには認証がない。--host に 127.0.0.1／localhost 以外を指定すると、"
            "同じネットワークから誰でも使える。",
            file=sys.stderr,
        )

    model = (env.get("LLM_MODEL") or "").strip() if mode == "openhands" else None
    app = App(mode, model=model)
    try:
        httpd = make_server(app, args.host, args.port)
    except OSError as exc:
        print(f"起動できない: {args.host}:{args.port} で待ち受けられない（{exc}）", file=sys.stderr)
        return 1

    shown_host = "127.0.0.1" if args.host in ("0.0.0.0", "") else args.host
    print(f"障害受付の画面: http://{shown_host}:{httpd.server_address[1]}/", flush=True)
    if mode == "openhands":
        print(f"モード: openhands（モデル: {model}）", flush=True)
    else:
        print("モード: practice（練習モード。モデルには接続せず、見本を流す）", flush=True)

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n終了する", flush=True)
    finally:
        httpd.server_close()
        app.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
