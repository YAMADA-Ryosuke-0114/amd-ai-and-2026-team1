"""解析エンジン。練習用（モデルに接続しない）と OpenHands 用の2種。

共通の口は start(最初のメッセージ) と send(返信)。出来事は、生成時に渡された
コールバックへ次の形で渡す。

    {"seq": 連番, "time": ISO 8601, "kind": 種類, "actor": 誰か,
     "title": 短い見出し, "text": 本文, "detail": 長い内容（無ければ省略）}

1案件につき1本の作業用スレッドで順に処理するので、呼び出し側（HTTPの処理）は止まらない。
openhands-sdk と openhands-tools は、OpenHands 用エンジンが動くときにだけ import する。
"""
from __future__ import annotations

import json
import os
import queue
import re
import sys
import threading
import traceback
from datetime import datetime
from pathlib import Path
from typing import Callable

ACTOR_USER = "利用者"
ACTOR_ORCHESTRATOR = "統括エージェント"
ACTOR_APP = "アプリ"

ORCHESTRATOR_NAME = "orchestrator-agent"
UNKNOWN = "不明"
RESULT_DETAIL_LIMIT = 2000
ARG_VALUE_LIMIT = 400
PREVIEW_LIMIT = 160

WORKSPACE_LABEL = "（作業フォルダ）"
SECRET_LABEL = "（APIキー）"

STATUS_TITLES = {
    "running": "解析を実行中",
    "waiting": "返信を待っている",
    "done": "完了",
    "error": "エラーで停止",
}
SEND_REFUSALS = {
    "idle": "まだ解析を始めていない",
    "running": "解析の実行中。返信待ちになってから送る",
    "done": "この案件は完了している",
    "error": "この案件はエラーで止まっている",
}


class EngineError(RuntimeError):
    """設定や前提の誤り。説明をそのまま利用者へ見せる。"""


class EngineBusy(RuntimeError):
    """いまは受け付けられない操作（二重の開始、実行中の返信など）。"""


class _Stopped(Exception):
    """close() による中断。"""


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def truncate_detail(text: str, limit: int = RESULT_DETAIL_LIMIT) -> str:
    """長い内容を limit 文字で切り、切ったことを明記する。"""
    if len(text) <= limit:
        return text
    return f"{text[:limit]}\n…（長いため、先頭の{limit}文字で切った。全体は{len(text)}文字）"


def openhands_available() -> tuple[bool, str]:
    """OpenHands を import できるかを確かめる。できなければ理由を返す。"""
    try:
        import openhands.sdk  # noqa: F401
        import openhands.tools  # noqa: F401
    except Exception as exc:  # ImportError 以外（依存の不整合など）も、使えない理由になる
        return False, f"openhands-sdk／openhands-tools を import できない（{type(exc).__name__}: {exc}）"
    return True, ""


# ---------------------------------------------------------------- 共通


class BaseEngine:
    """状態（idle → running ⇄ waiting → done / error）と、出来事の連番を管理する。"""

    def __init__(self, on_event: Callable[[dict], None]):
        self._on_event = on_event
        self._state_lock = threading.Lock()  # 状態の変更と、それに伴う出来事の順序を守る
        self._emit_lock = threading.Lock()   # 連番の採番とコールバックの呼び出しを1つにする
        self._state = "idle"
        self._seq = 0
        self._jobs: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None
        self._closed = threading.Event()

    @property
    def state(self) -> str:
        return self._state

    def start(self, text: str) -> None:
        """解析を始める。2回目以降は EngineBusy。"""
        with self._state_lock:
            if self._state != "idle":
                raise EngineBusy("この案件は、既に解析を始めている")
            self._state = "running"
            self._emit("user", ACTOR_USER, "障害受付フォーム", "フォームを送信した（全文は詳しい内容にある）。", text)
            self._emit_status("running")
            self._thread = threading.Thread(target=self._work, name="analysis-engine", daemon=True)
            self._thread.start()
            self._jobs.put(("start", text))

    def send(self, text: str) -> None:
        """利用者の返信を送り、解析を続ける。返信待ち以外のときは EngineBusy。"""
        with self._state_lock:
            if self._state != "waiting":
                raise EngineBusy(SEND_REFUSALS.get(self._state, "いまは返信を受け付けられない"))
            self._state = "running"
            self._emit("user", ACTOR_USER, "返信", text)
            self._emit_status("running")
            self._jobs.put(("send", text))

    def close(self) -> None:
        """作業用スレッドを止める。実行中の処理は、次の区切りで終わる。"""
        self._closed.set()
        self._jobs.put(("close", ""))

    # --- 下位クラスが実装する。戻り値は次の状態（"waiting" か "done"）

    def _run_start(self, text: str) -> str:
        raise NotImplementedError

    def _run_send(self, text: str) -> str:
        raise NotImplementedError

    # --- 内部

    def _work(self) -> None:
        while True:
            op, text = self._jobs.get()
            if op == "close":
                return
            try:
                final = self._run_start(text) if op == "start" else self._run_send(text)
            except _Stopped:
                return
            except Exception as exc:  # 握りつぶさず、画面へ流す
                self._report_failure(exc)
                final = "error"
            with self._state_lock:
                self._state = final
                self._emit_status(final)
            if final in ("done", "error"):
                return

    def _report_failure(self, exc: Exception) -> None:
        if isinstance(exc, EngineError):
            self._emit("error", ACTOR_APP, "解析を始められない", str(exc))
            return
        self._emit("error", ACTOR_APP, "解析が失敗した", f"{type(exc).__name__}: {exc}")
        trace = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
        print(self._clean(trace), file=sys.stderr, end="")

    def _status_title(self, status: str) -> str:
        return STATUS_TITLES.get(status, status)

    def _emit_status(self, status: str) -> None:
        self._emit("status", ACTOR_APP, self._status_title(status), status)

    def _clean(self, text: str) -> str:
        """画面へ出す前の置き換え。必要なエンジンが上書きする。"""
        return text

    def _emit(self, kind: str, actor: str, title: str, text: str, detail: str | None = None) -> None:
        with self._emit_lock:
            self._seq += 1
            event = {
                "seq": self._seq,
                "time": now_iso(),
                "kind": kind,
                "actor": self._clean(actor),
                "title": self._clean(title),
                "text": self._clean(text),
            }
            if detail:
                event["detail"] = self._clean(detail)
            self._on_event(event)


# ---------------------------------------------------------------- 練習用

PRACTICE_PREFIX = "【練習モードの見本】"
PRACTICE_STATUS_PREFIX = "練習モード（見本）："

_FIELD_LINE_RE = re.compile(r"^-\s+(.+?):(?:\s+(.*))?$")
_MATERIALS_NOTE_RE = re.compile(r"^materials/ に資料 (\d+) 件", re.MULTILINE)

# (委任先, 役割の呼び名, 依頼内容の見本, 結果の見本)。原因や数値は書かない
PRACTICE_DELEGATIONS = (
    (
        "material-ingestion-agent",
        "資料取り込み役",
        "受け取った資料を原本のまま登録し、台帳を作る。",
        "ここに、取り込んだ資料の一覧と資料ID（M-xxx）が入ります。",
    ),
    (
        "log-analysis-agent",
        "ログ解析役",
        "ログをプログラムで集計し、変化が始まった時点を探す。",
        "ここに、集計結果の要約と根拠ID（E-xxx）が入ります。",
    ),
    (
        "timeline-organizer",
        "時系列整理役",
        "複数の資料の出来事を、同じ時間軸に並べる。",
        "ここに、時間順に並べた出来事の要約が入ります。",
    ),
    (
        "challenger",
        "反論役",
        "結論の案を否定する立場から、見落としと矛盾を調べる。",
        "ここに、反証と、残った疑問が入ります。",
    ),
    (
        "reporter",
        "報告役",
        "事実・推測・不明を分けた報告書を作る。",
        "ここに、報告書の保存先と要約が入ります。",
    ),
)


def parse_form_fields(markdown: str) -> list[tuple[str, str]]:
    """フォームのMarkdownから、(項目ラベル, 値) を並び順に取り出す。"""
    fields = []
    in_section = False
    for line in markdown.split("\n"):
        if line.startswith("## "):
            in_section = True
            continue
        if not in_section:
            continue
        match = _FIELD_LINE_RE.match(line)
        if match:
            fields.append((match.group(1), (match.group(2) or "").strip()))
    return fields


class PracticeEngine(BaseEngine):
    """モデルに接続せず、決まった台本を流す。画面の流れを試すためのもの。"""

    def __init__(self, on_event: Callable[[dict], None], *, interval: float = 0.8):
        super().__init__(on_event)
        self._interval = max(0.0, float(interval))
        self._materials = 0

    def _status_title(self, status: str) -> str:
        if status == "running":
            return PRACTICE_STATUS_PREFIX + "実際の解析は行いません"
        return PRACTICE_STATUS_PREFIX + super()._status_title(status)

    def _step(self, kind: str, actor: str, title: str, text: str, detail: str | None = None) -> None:
        """少し間を置いてから、見本であることを明記して流す。"""
        if self._closed.wait(self._interval):
            raise _Stopped()
        self._emit(kind, actor, title, PRACTICE_PREFIX + text, PRACTICE_PREFIX + detail if detail else None)

    def _run_start(self, text: str) -> str:
        fields = parse_form_fields(text)
        unknown = [label for label, value in fields if value in ("", UNKNOWN)]
        filled = len(fields) - len(unknown)
        note = _MATERIALS_NOTE_RE.search(text)
        self._materials = int(note.group(1)) if note else 0
        actor = ACTOR_ORCHESTRATOR

        self._step(
            "message", actor, "練習モードの案内",
            "これは練習モードです。ここから流れる内容は、画面の流れを試すための見本で、"
            "実際の解析結果ではありません。モデルには接続していません。",
        )
        self._step("message", actor, "フォームの受け取り", "障害受付フォームを受け取りました。")
        self._step(
            "thought", actor, "記入状況を数える",
            "まず、どの項目が記入済みで、どの項目が「不明」かを数える。書かれている内容は、もう一度聞かない。",
        )
        self._step(
            "message", actor, "記入状況",
            f"フォームの{len(fields)}項目のうち、記入済みは{filled}項目、「不明」は{len(unknown)}項目です。"
            f"添付された資料は{self._materials}件です。"
            "この件数だけは、送信された内容を実際に数えた値です。",
        )
        self._step(
            "thought", actor, "申告を記録する",
            "記入内容は申告であり、解析で確かめた事実ではない。原文のまま作業フォルダへ記録し、"
            "裏付けが取れた時点で根拠IDを付ける。",
        )
        self._step(
            "action", actor, "申告を作業フォルダへ記録する",
            "申告の原文を記録する場面の見本です。練習モードでは、実際には書き込みません。",
            "道具: file_editor\n操作: create\n書き込み先: case/case.md",
        )
        self._step("result", actor, "記録の結果", "ここに、記録した結果が入ります。")

        if unknown:
            self._step(
                "message", actor, "追加の質問",
                f"追加の質問の見本です。フォームでは「{unknown[0]}」が不明になっています。"
                "分かる範囲で教えてください。練習モードでは、返信の内容は解析に使いません。",
            )
            return "waiting"

        self._step("message", actor, "追加の質問", "不明の項目がないため、追加の質問は出しません。")
        self._play_delegations()
        return "done"

    def _run_send(self, text: str) -> str:
        self._step(
            "message", ACTOR_ORCHESTRATOR, "返信の受け取り",
            "返信を受け取りました。実際の解析では、この内容を記録してから次の作業を決めます。",
        )
        self._play_delegations()
        return "done"

    def _play_delegations(self) -> None:
        self._step(
            "thought", ACTOR_ORCHESTRATOR, "委任の順序を決める",
            "ここからは、専門のエージェントへ順に委任する流れの見本を流す。",
        )
        for name, role, request, result in PRACTICE_DELEGATIONS:
            self._step("delegate", ACTOR_ORCHESTRATOR, f"{name}（{role}）", f"依頼内容の見本です。{request}")
            self._step("result", name, f"{role}からの結果", result)
        self._step(
            "message", ACTOR_ORCHESTRATOR, "練習モードの終わり",
            "練習モードはここまでです。実際の解析には、モデルの接続先とAPIキーを設定して起動します。",
        )


# ---------------------------------------------------------------- OpenHands 用

_TARGET_KEYS = ("subagent_type", "agent_type", "agent_name", "agent", "subagent", "name")
_REQUEST_KEYS = ("prompt", "task", "instructions", "message", "description")


def _join_text(items) -> str:
    """TextContent のリストなどから、.text をつなぐ。文字のない要素は飛ばす。"""
    if items is None:
        return ""
    if isinstance(items, str):
        return items
    try:
        iterator = iter(items)
    except TypeError:
        return ""
    parts = []
    for item in iterator:
        text = item if isinstance(item, str) else getattr(item, "text", None)
        if isinstance(text, str) and text:
            parts.append(text)
    return "\n".join(parts)


def _preview(text: str) -> str:
    """最初の中身のある行を、短い本文として返す。"""
    first = next((line.strip() for line in text.splitlines() if line.strip()), "")
    return first if len(first) <= PREVIEW_LIMIT else first[:PREVIEW_LIMIT] + "…"


def _first_text(data: dict, keys: tuple[str, ...]) -> str:
    for key in keys:
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


class OpenHandsEngine(BaseEngine):
    """OpenHands の会話を1案件に1つ持ち、出来事を画面用の形へ変換する。"""

    def __init__(
        self,
        on_event: Callable[[dict], None],
        *,
        workspace_dir: Path | str,
        plugin_dir: Path | str,
        llm=None,
        env=None,
    ):
        super().__init__(on_event)
        self._workspace = Path(workspace_dir)
        self._plugin_dir = Path(plugin_dir)
        self._llm = llm  # 渡されたらそれを使い、環境変数を見ない
        self._env = os.environ if env is None else env
        self._conversation = None
        self._delegates: dict[str, str] = {}  # tool_call_id → 委任先

        paths = {str(self._workspace), os.path.abspath(self._workspace), os.path.realpath(self._workspace)}
        # 長い方から置き換える（/private/var/… と /var/… のように、片方がもう片方を含むため）
        self._paths = sorted((p for p in paths if len(p) > 1), key=len, reverse=True)
        self._secrets = self._collect_secrets()

    def close(self) -> None:
        super().close()
        conversation = self._conversation
        if conversation is not None and hasattr(conversation, "close"):
            try:
                conversation.close()
            except Exception as exc:  # 終了処理の失敗は、原因を標準エラーへ残す
                print(f"会話の終了処理に失敗した: {type(exc).__name__}", file=sys.stderr)

    # --- 画面へ出す前の置き換え

    def _collect_secrets(self) -> list[str]:
        values = []
        if self._llm is None:
            values.append(self._env.get("LLM_API_KEY"))
        else:
            key = getattr(self._llm, "api_key", None)
            getter = getattr(key, "get_secret_value", None)
            values.append(getter() if callable(getter) else key)
        return [v for v in values if isinstance(v, str) and len(v) >= 6]

    def _clean(self, text: str) -> str:
        if not isinstance(text, str):
            text = str(text)
        for secret in self._secrets:
            text = text.replace(secret, SECRET_LABEL)
        for path in self._paths:
            text = text.replace(path, WORKSPACE_LABEL)
        return text

    # --- 会話

    def _ensure_conversation(self):
        if self._conversation is not None:
            return self._conversation

        model = api_key = None
        if self._llm is None:
            model = (self._env.get("LLM_MODEL") or "").strip()
            api_key = self._env.get("LLM_API_KEY") or ""
            if not model:
                raise EngineError(
                    "環境変数 LLM_MODEL が設定されていない。使うモデル名を設定して、サーバーを起動し直す。"
                )
            if not api_key:
                raise EngineError(
                    "環境変数 LLM_API_KEY が設定されていない。APIキーを設定して、サーバーを起動し直す。"
                )

        try:
            from openhands.sdk import LLM, Agent, AgentContext, Conversation
            from openhands.sdk.plugin import Plugin, PluginSource
            from openhands.sdk.tool import Tool
            from openhands.tools.file_editor import FileEditorTool
            from openhands.tools.task import TaskToolSet
            from openhands.tools.terminal import TerminalTool
            from pydantic import SecretStr
        except ImportError as exc:
            raise EngineError(
                f"openhands-sdk と openhands-tools を import できない（{exc}）。"
                "入れてから起動し直すか、--mode practice で起動する。"
            ) from exc

        llm = self._llm
        if llm is None:
            llm = LLM(
                usage_id="incident-intake",
                model=model,
                api_key=SecretStr(api_key),
                base_url=self._env.get("LLM_BASE_URL") or None,
            )

        plugin = Plugin.load(str(self._plugin_dir))
        orchestrator = next((a for a in plugin.agents if a.name == ORCHESTRATOR_NAME), None)
        if orchestrator is None:
            raise EngineError(f"プラグインに {ORCHESTRATOR_NAME} の定義がない。")

        agent = Agent(
            llm=llm,
            tools=[Tool(name=TerminalTool.name), Tool(name=FileEditorTool.name), Tool(name=TaskToolSet.name)],
            agent_context=AgentContext(system_message_suffix=orchestrator.system_prompt),
        )
        self._conversation = Conversation(
            agent=agent,
            workspace=str(self._workspace),
            plugins=[PluginSource(source=str(self._plugin_dir))],
            callbacks=[self._on_sdk_event],
            visualizer=None,
        )
        return self._conversation

    def _converse(self, text: str) -> str:
        conversation = self._ensure_conversation()
        conversation.send_message(text)
        conversation.run()
        # 会話の実行状態が終了を示していても、利用者が続けて返信できるように返信待ちにする
        return "waiting"

    def _run_start(self, text: str) -> str:
        return self._converse(text)

    def _run_send(self, text: str) -> str:
        return self._converse(text)

    # --- 出来事の変換（型名で判定する。import できない型に依存しない）

    def _on_sdk_event(self, event) -> None:
        try:
            self._convert(event)
        except Exception as exc:  # 変換の失敗で解析を止めない。失敗したことは画面へ流す
            self._emit(
                "error", ACTOR_APP, "出来事を画面用に変換できなかった",
                f"{type(event).__name__}: {type(exc).__name__}: {exc}",
            )

    def _convert(self, event) -> None:
        name = type(event).__name__
        if name == "ActionEvent":
            self._convert_action(event)
        elif name == "ObservationEvent":
            self._convert_observation(event)
        elif name == "MessageEvent":
            self._convert_message(event)
        elif "Error" in name:
            self._convert_error(event)
        # それ以外（SystemPromptEvent など）は流さない

    def _emit_thoughts(self, reasoning, thought) -> None:
        reasoning = reasoning.strip() if isinstance(reasoning, str) else ""
        thought = thought.strip()
        if reasoning:
            self._emit("thought", ACTOR_ORCHESTRATOR, "考え（推論）", reasoning)
        if thought and thought != reasoning:  # 同じ文章を二重に流さない
            self._emit("thought", ACTOR_ORCHESTRATOR, "考え", thought)

    def _action_args(self, event) -> dict:
        """道具の引数を dict で取り出す。取り出せなければ空の dict。"""
        data = None
        action = getattr(event, "action", None)
        dump = getattr(action, "model_dump", None)
        if callable(dump):
            try:
                data = dump(exclude_none=True)
            except Exception:
                data = None  # 下の tool_call.arguments から取り出す
        if not isinstance(data, dict):
            raw = getattr(getattr(event, "tool_call", None), "arguments", None)
            if isinstance(raw, str):
                try:
                    data = json.loads(raw)
                except ValueError:
                    data = None
        if not isinstance(data, dict):
            return {}
        return {str(key): value for key, value in data.items() if key != "kind"}

    def _summarize_args(self, args: dict) -> str:
        lines = []
        for key, value in args.items():
            if not isinstance(value, str):
                value = json.dumps(value, ensure_ascii=False, default=str)
            value = self._clean(value)
            if len(value) > ARG_VALUE_LIMIT:
                value = f"{value[:ARG_VALUE_LIMIT]}…（以下略。全体は{len(value)}文字）"
            lines.append(f"{key}: {value}")
        return truncate_detail("\n".join(lines))

    def _convert_action(self, event) -> None:
        self._emit_thoughts(getattr(event, "reasoning_content", None), _join_text(getattr(event, "thought", None)))

        tool = str(getattr(event, "tool_name", "") or "")
        action = getattr(event, "action", None)
        args = self._action_args(event)

        if tool == "task":
            target = _first_text(args, _TARGET_KEYS)
            request = _first_text(args, _REQUEST_KEYS)
            if not target or not request:
                # 取り出せなければ、action の文字列表現を使う
                raw = str(action) if action is not None else json.dumps(args, ensure_ascii=False, default=str)
                request = request or truncate_detail(self._clean(raw))
            call_id = getattr(event, "tool_call_id", None)
            if target and isinstance(call_id, str):
                self._delegates[call_id] = target
            self._emit("delegate", ACTOR_ORCHESTRATOR, target or "委任", request)
            return

        summary = getattr(event, "summary", None)
        title = summary.strip() if isinstance(summary, str) and summary.strip() else f"{tool or '道具'} を実行する"
        self._emit("action", ACTOR_ORCHESTRATOR, title, f"道具: {tool or '不明'}", self._summarize_args(args) or None)

    def _convert_observation(self, event) -> None:
        tool = str(getattr(event, "tool_name", "") or "道具")
        content = getattr(getattr(event, "observation", None), "to_llm_content", None)
        if callable(content):
            content = content()
        call_id = getattr(event, "tool_call_id", None)
        actor = (self._delegates.pop(call_id, None) if isinstance(call_id, str) else None) or ACTOR_ORCHESTRATOR

        # 置き換えを先に行う（切った位置でAPIキーなどが半分だけ残らないようにする）
        full = self._clean(_join_text(content)).strip()
        if not full:
            self._emit("result", actor, f"{tool} の結果", "（出力なし）")
            return
        preview = _preview(full)
        self._emit("result", actor, f"{tool} の結果", preview, truncate_detail(full) if full != preview else None)

    def _convert_message(self, event) -> None:
        if getattr(event, "source", None) != "agent":
            return  # 利用者の発言は、アプリ側で既に流している
        message = getattr(event, "llm_message", None)
        text = _join_text(getattr(message, "content", None)).strip()
        self._emit_thoughts(getattr(message, "reasoning_content", None), "")
        if text:
            self._emit("message", ACTOR_ORCHESTRATOR, "発言", text)

    def _convert_error(self, event) -> None:
        parts = []
        for attr in ("error", "detail", "message"):
            value = getattr(event, attr, None)
            if isinstance(value, str) and value.strip() and value.strip() not in parts:
                parts.append(value.strip())
        full = self._clean("\n".join(parts) or str(event))
        tool = getattr(event, "tool_name", None)
        title = f"{tool} でエラー" if isinstance(tool, str) and tool else f"エラー（{type(event).__name__}）"
        preview = _preview(full) or "（内容なし）"
        self._emit("error", ACTOR_ORCHESTRATOR, title, preview, truncate_detail(full) if full != preview else None)
