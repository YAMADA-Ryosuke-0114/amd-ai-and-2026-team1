"""アプリのテスト。標準ライブラリだけで動く。

リポジトリのルートで:
    python3 -m unittest discover -s app/tests -v

OpenHands 用エンジンを実物で確かめるテストは、openhands-sdk を import できる場合だけ実行する。
"""
import contextlib
import http.client
import io
import json
import shutil
import sys
import tempfile
import threading
import time
import unicodedata
import unittest
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

APP_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_DIR))

import engines  # noqa: E402
import server  # noqa: E402
import workspace  # noqa: E402

HOST = "127.0.0.1"
FORM_MD = workspace.PLUGIN_DIR / "skills" / "intake-triage" / "assets" / "intake-form.md"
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
PRACTICE_DELEGATES = (
    "material-ingestion-agent",
    "log-analysis-agent",
    "timeline-organizer",
    "challenger",
    "reporter",
)


def canonical_form():
    """項目の正本（Markdown）から、(セクション名, [項目ラベル]) の並びを取り出す。"""
    sections = []
    for line in FORM_MD.read_text(encoding="utf-8").split("\n"):
        if line.startswith("## "):
            sections.append((line[3:].strip(), []))
        elif line.startswith("- ") and sections:
            sections[-1][1].append(line[2:].split(":", 1)[0].strip())
    return sections


def json_of(raw: bytes):
    return json.loads(raw.decode("utf-8"))


def temp_dir(test: unittest.TestCase) -> Path:
    path = Path(tempfile.mkdtemp(prefix="intake-test-"))
    test.addCleanup(shutil.rmtree, path, ignore_errors=True)
    return path


class Collector:
    """エンジンのコールバック。届いた出来事をためて、状態の変化を待てるようにする。"""

    def __init__(self):
        self.events = []
        self._cond = threading.Condition()

    def __call__(self, event):
        with self._cond:
            self.events.append(event)
            self._cond.notify_all()

    def wait_status(self, statuses, timeout=10.0, after=0):
        """seq が after より後で、text が statuses のどれかである status の出来事を待つ。"""
        deadline = time.monotonic() + timeout
        with self._cond:
            while True:
                for event in self.events:
                    if event["seq"] > after and event["kind"] == "status" and event["text"] in statuses:
                        return event
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise AssertionError(
                        f"状態 {sorted(statuses)} が届かない: "
                        + json.dumps(self.events, ensure_ascii=False, indent=1)
                    )
                self._cond.wait(remaining)


# ---------------------------------------------------------------- フォームのMarkdown


class FormMarkdownTest(unittest.TestCase):
    def setUp(self):
        self.schema = workspace.load_schema()
        self.labels = [field["label"] for field in workspace.iter_fields(self.schema)]

    def test_schema_matches_canonical_form(self):
        canonical = canonical_form()
        actual = [(s["title"], [f["label"] for f in s["fields"]]) for s in self.schema["sections"]]
        self.assertEqual(actual, canonical)
        self.assertEqual(self.schema["form_version"], 2)
        self.assertEqual(len(canonical), 8)

    def test_blank_becomes_unknown_and_lines_are_joined(self):
        markdown = workspace.build_form_markdown(
            self.schema,
            {
                "症状": "社外のサイトを開けない\n\n  再起動で直る  \r\n再発する",
                "現在の状態": "継続中",
                "発生日時": "   ",
            },
        )
        lines = markdown.split("\n")
        self.assertEqual(lines[:6], ["# 障害受付フォーム", "", "form_version: 2", "", "## 1. 対象機器", ""])
        self.assertIn("- 症状: 社外のサイトを開けない ／ 再起動で直る ／ 再発する", lines)
        self.assertIn("- 現在の状態: 継続中", lines)
        self.assertIn("- 発生日時: 不明", lines)
        self.assertIn("- 製品名・型番: 不明", lines)
        self.assertTrue(markdown.endswith("- 自由記述: 不明\n"))

    def test_fields_follow_schema_order(self):
        markdown = workspace.build_form_markdown(self.schema, {})
        expected = []
        for section in self.schema["sections"]:
            expected.append(f"## {section['title']}")
            expected += [f"- {field['label']}: 不明" for field in section["fields"]]
        actual = [line for line in markdown.split("\n") if line.startswith(("## ", "- "))]
        self.assertEqual(actual, expected)
        self.assertEqual(engines.parse_form_fields(markdown), [(label, "不明") for label in self.labels])

    def test_value_cannot_add_lines(self):
        markdown = workspace.build_form_markdown(
            self.schema, {"自由記述": "a\n## 9. 偽のセクション\n- 偽の項目: x\u2028y"}
        )
        self.assertTrue(markdown.endswith("- 自由記述: a ／ ## 9. 偽のセクション ／ - 偽の項目: x ／ y\n"))
        self.assertEqual(len(engines.parse_form_fields(markdown)), len(self.labels))

    def test_rejects_answers_that_do_not_fit(self):
        for bad in ({"無い項目": "x"}, {"症状": 1}, {"現在の状態": "たぶん継続"}, ["症状"]):
            with self.subTest(bad=bad), self.assertRaises(workspace.FormError):
                workspace.build_form_markdown(self.schema, bad)

    def test_materials_note(self):
        self.assertEqual(workspace.materials_note([]), "")
        self.assertEqual(
            workspace.materials_note(["a.log", "b.cfg"]),
            "\nmaterials/ に資料 2 件（a.log、b.cfg）を置いた。\n",
        )


# ---------------------------------------------------------------- 資料


class MaterialTest(unittest.TestCase):
    def setUp(self):
        self.root = temp_dir(self)
        self.materials = self.root / "materials"
        self.materials.mkdir()

    def test_safe_filename(self):
        expected = {
            "../../etc/passwd": "passwd",
            "C:\\Users\\a\\router log(1).txt": "router_log_1_.txt",
            "..": "material",
            "": "material",
            ".env": "env",
            "ルーター設定.log": "ルーター設定.log",
            "a/b\x00c.txt": "b_c.txt",
            "report..final...txt": "report.final.txt",
        }
        for raw, name in expected.items():
            with self.subTest(raw=raw):
                self.assertEqual(workspace.safe_filename(raw), name)

    def test_safe_filename_normalizes_and_limits_length(self):
        decomposed = "カ\u3099.log"  # 「ガ」を2文字で表したもの
        self.assertEqual(workspace.safe_filename(decomposed), unicodedata.normalize("NFC", decomposed))
        long_name = workspace.safe_filename("あ" * 200 + ".log")
        self.assertTrue(long_name.endswith(".log"))
        self.assertLessEqual(len(long_name.encode("utf-8")), workspace.MAX_NAME_BYTES)
        for raw in ("../x", "/abs/y", "..\\z", ".hidden", "a b", "-rf", "x\ny"):
            name = workspace.safe_filename(raw)
            with self.subTest(raw=raw):
                self.assertFalse(name.startswith((".", "-")))
                self.assertTrue(all(ch.isalnum() or ch in "._-" for ch in name), name)

    def test_same_name_gets_a_number(self):
        names = [
            workspace.save_material(self.root, "../a.log", io.BytesIO(data), len(data))
            for data in (b"1", b"22", b"333")
        ]
        self.assertEqual(names, ["a.log", "a-2.log", "a-3.log"])
        self.assertEqual((self.materials / "a.log").read_bytes(), b"1")
        self.assertEqual((self.materials / "a-2.log").read_bytes(), b"22")
        self.assertEqual((self.materials / "a-3.log").read_bytes(), b"333")

    def test_size_limit_and_short_body(self):
        with self.assertRaises(workspace.MaterialError) as caught:
            workspace.save_material(self.root, "big.log", io.BytesIO(b"x" * 11), 11, max_bytes=10)
        self.assertEqual(caught.exception.status, 413)
        with self.assertRaises(workspace.MaterialError) as caught:
            workspace.save_material(self.root, "cut.log", io.BytesIO(b"abc"), 10)
        self.assertEqual(caught.exception.status, 400)
        self.assertEqual(list(self.materials.iterdir()), [])  # 途中までのファイルを残さない

    def test_default_limits(self):
        self.assertEqual(workspace.MAX_MATERIAL_BYTES, 20 * 1024 * 1024)
        self.assertEqual(workspace.MAX_MATERIALS, 10)


# ---------------------------------------------------------------- 作業フォルダ


class WorkspaceTest(unittest.TestCase):
    def test_prepare_workspace(self):
        runs = temp_dir(self)
        case_id = workspace.new_case_id()
        root = workspace.prepare_workspace(case_id, "# 障害受付フォーム\n", runs_dir=runs)

        self.assertEqual(root, runs / case_id)
        for rel in WORKSPACE_DIRS:
            with self.subTest(rel=rel):
                self.assertTrue((root / rel).is_dir())
        self.assertEqual((root / "AGENTS.md").read_bytes(), workspace.AGENTS_TEMPLATE.read_bytes())

        skills_dir = root / ".agents" / "skills"
        skills = sorted(p.name for p in skills_dir.iterdir() if p.is_dir())
        source = sorted(p.name for p in (workspace.PLUGIN_DIR / "skills").iterdir() if p.is_dir())
        self.assertEqual(skills, source)
        self.assertEqual(len(skills), 14)
        self.assertIn("workspace-conventions", skills)
        for name in skills:
            with self.subTest(skill=name):
                self.assertTrue((skills_dir / name / "SKILL.md").is_file())
        self.assertTrue((skills_dir / "intake-triage" / "assets" / "intake-form.md").is_file())

        self.assertEqual((root / "share" / "intake-form.md").read_text(encoding="utf-8"), "# 障害受付フォーム\n")
        # case/ は統括エージェントが書く場所。アプリは何も書かない
        self.assertEqual([p.name for p in (root / "case").iterdir()], ["evidence"])
        self.assertEqual(list((root / "case" / "evidence").iterdir()), [])

        with self.assertRaises(FileExistsError):
            workspace.prepare_workspace(case_id, "x", runs_dir=runs)

    def test_rejects_bad_case_id(self):
        runs = temp_dir(self)
        for bad in ("../x", "abc", "A" * 32, "0" * 31 + "/"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                workspace.prepare_workspace(bad, "x", runs_dir=runs)
        self.assertEqual(list(runs.iterdir()), [])

    def test_case_ids_are_hard_to_guess(self):
        ids = {workspace.new_case_id() for _ in range(50)}
        self.assertEqual(len(ids), 50)
        for case_id in ids:
            self.assertRegex(case_id, r"^[0-9a-f]{32}$")


# ---------------------------------------------------------------- 練習用エンジン


class PracticeEngineTest(unittest.TestCase):
    def make(self, answers):
        schema = workspace.load_schema()
        markdown = workspace.build_form_markdown(schema, answers)
        collector = Collector()
        engine = engines.PracticeEngine(collector, interval=0)
        self.addCleanup(engine.close)
        return engine, collector, markdown, len(list(workspace.iter_fields(schema)))

    def check_practice_marks(self, events):
        """見本であることが、すべての出来事で分かること。形がそろっていること。"""
        for event in events:
            with self.subTest(seq=event["seq"]):
                self.assertLessEqual({"seq", "time", "kind", "actor", "title", "text"}, set(event))
                datetime.fromisoformat(event["time"])
                if event["kind"] == "user":
                    self.assertEqual(event["actor"], "利用者")
                elif event["kind"] == "status":
                    self.assertIn(event["text"], ("running", "waiting", "done"))
                    self.assertIn("練習モード", event["title"])
                else:
                    self.assertTrue(event["text"].startswith(engines.PRACTICE_PREFIX), event)

    def test_start_question_reply_done(self):
        engine, collector, markdown, total = self.make(
            {"症状": "社外のサイトを開けない", "発生日時": "2026-11-17 09:30 JST ごろから"}
        )
        first_message = markdown + workspace.materials_note(["a.log", "b.log"])

        with self.assertRaises(engines.EngineBusy):
            engine.send("まだ始めていない")
        engine.start(first_message)
        with self.assertRaises(engines.EngineBusy):
            engine.start(first_message)

        waiting = collector.wait_status({"waiting", "done", "error"})
        self.assertEqual(waiting["text"], "waiting")
        first = list(collector.events)
        self.assertEqual(first[-1], waiting)
        self.assertEqual([e["kind"] for e in first[:3]], ["user", "status", "message"])
        self.assertEqual(first[0]["detail"], first_message)
        self.assertEqual(first[1]["text"], "running")
        self.assertIn("実際の解析結果ではありません", first[2]["text"])

        texts = "\n".join(e["text"] for e in first)
        self.assertIn(f"フォームの{total}項目のうち、記入済みは2項目、「不明」は{total - 2}項目", texts)
        self.assertIn("添付された資料は2件", texts)
        kinds = [e["kind"] for e in first]
        for kind in ("thought", "action", "result"):
            self.assertIn(kind, kinds)
        # 質問は、不明の項目のうち1つについて、1つだけ
        question = first[-2]
        self.assertEqual(question["kind"], "message")
        self.assertIn("「製品名・型番」", question["text"])

        engine.send("型番はXX-1000")
        done = collector.wait_status({"done", "error"}, after=waiting["seq"])
        self.assertEqual(done["text"], "done")
        events = list(collector.events)
        self.assertEqual(events[-1], done)
        self.assertEqual([e["seq"] for e in events], list(range(1, len(events) + 1)))  # 連番が抜けない

        later = events[len(first):]
        self.assertEqual([e["kind"] for e in later[:2]], ["user", "status"])
        self.assertEqual(later[0]["text"], "型番はXX-1000")
        self.assertEqual(later[1]["text"], "running")
        delegates = [e for e in later if e["kind"] == "delegate"]
        self.assertEqual(len(delegates), len(PRACTICE_DELEGATES))
        for event, name in zip(delegates, PRACTICE_DELEGATES):
            self.assertIn(name, event["title"])
            self.assertEqual(event["actor"], "統括エージェント")
            # 委任の次に、その委任先からの結果が続く
            answer = events[event["seq"]]
            self.assertEqual((answer["kind"], answer["actor"]), ("result", name))
        self.assertEqual(events[-2]["kind"], "message")
        self.assertIn("練習モードはここまで", events[-2]["text"])
        self.assertEqual([e["text"] for e in events if e["kind"] == "status"], ["running", "waiting", "running", "done"])

        self.check_practice_marks(events)
        with self.assertRaises(engines.EngineBusy):
            engine.send("完了後の返信")

    def test_no_question_when_nothing_is_unknown(self):
        schema = workspace.load_schema()
        answers = {
            field["label"]: field["options"][0] if field["type"] == "select" else "記入した"
            for field in workspace.iter_fields(schema)
        }
        engine, collector, markdown, total = self.make(answers)
        engine.start(markdown)
        final = collector.wait_status({"waiting", "done", "error"})
        self.assertEqual(final["text"], "done")
        events = list(collector.events)
        self.assertEqual([e["seq"] for e in events], list(range(1, len(events) + 1)))
        self.assertEqual([e["text"] for e in events if e["kind"] == "status"], ["running", "done"])
        texts = "\n".join(e["text"] for e in events)
        self.assertIn(f"記入済みは{total}項目、「不明」は0項目", texts)
        self.assertIn("添付された資料は0件", texts)
        self.assertEqual(sum(e["kind"] == "delegate" for e in events), len(PRACTICE_DELEGATES))
        self.check_practice_marks(events)


# ---------------------------------------------------------------- 出来事の変換（OpenHands 用。SDKなしで確かめる）


def fake(type_name, **attrs):
    """指定した型名のオブジェクトを作る（エンジンは型名で判定する）。"""
    obj = type(type_name, (), {})()
    for key, value in attrs.items():
        setattr(obj, key, value)
    return obj


class Text:
    def __init__(self, text):
        self.text = text


class FakeAction:
    def __init__(self, **data):
        self._data = data

    def model_dump(self, exclude_none=False):
        return dict(self._data, kind="FakeAction")


class EventConversionTest(unittest.TestCase):
    SECRET = "sk-test-secret-123456"

    def setUp(self):
        self.root = temp_dir(self)
        self.collector = Collector()
        self.engine = engines.OpenHandsEngine(
            self.collector,
            workspace_dir=self.root,
            plugin_dir=workspace.PLUGIN_DIR,
            env={"LLM_API_KEY": self.SECRET},
        )

    def feed(self, *events):
        for event in events:
            self.engine._on_sdk_event(event)
        return self.collector.events

    def test_thought_action_result_message(self):
        path = str(self.root / "share" / "note.md")
        events = self.feed(
            fake("SystemPromptEvent"),
            fake("MessageEvent", source="user", llm_message=fake("Message", content=[Text("フォーム")])),
            fake(
                "ActionEvent",
                thought=[Text("申告を記録します。")],
                reasoning_content="フォームが届いた。まず原文を記録する。",
                tool_name="file_editor",
                tool_call_id="c1",
                summary=None,
                action=FakeAction(command="create", path=path, file_text="x\n"),
            ),
            fake(
                "ObservationEvent",
                tool_name="file_editor",
                tool_call_id="c1",
                observation=fake("Observation", to_llm_content=[Text(f"File created successfully at: {path}")]),
            ),
            fake(
                "MessageEvent",
                source="agent",
                llm_message=fake("Message", content=[Text("記録しました。")], reasoning_content=None),
            ),
        )
        self.assertEqual([e["kind"] for e in events], ["thought", "thought", "action", "result", "message"])
        self.assertEqual([e["seq"] for e in events], [1, 2, 3, 4, 5])
        self.assertEqual(events[0]["text"], "フォームが届いた。まず原文を記録する。")
        self.assertEqual(events[1]["text"], "申告を記録します。")
        self.assertEqual(events[2]["title"], "file_editor を実行する")
        self.assertIn("command: create", events[2]["detail"])
        self.assertIn("path: （作業フォルダ）/share/note.md", events[2]["detail"])
        self.assertNotIn("kind:", events[2]["detail"])
        self.assertEqual(events[3]["text"], "File created successfully at: （作業フォルダ）/share/note.md")
        self.assertNotIn("detail", events[3])
        self.assertEqual(events[4]["text"], "記録しました。")
        self.assertTrue(all(e["actor"] == "統括エージェント" for e in events))
        self.assertNotIn(str(self.root), json.dumps(events, ensure_ascii=False))

    def test_same_thought_is_not_repeated(self):
        events = self.feed(
            fake(
                "ActionEvent",
                thought=[Text("同じ文章")],
                reasoning_content="同じ文章",
                tool_name="terminal",
                tool_call_id="c1",
                summary="ログの行数を数える",
                action=FakeAction(command="wc -l materials/a.log"),
            )
        )
        self.assertEqual([e["kind"] for e in events], ["thought", "action"])
        self.assertEqual(events[1]["title"], "ログの行数を数える")

    def test_task_becomes_delegate(self):
        events = self.feed(
            fake(
                "ActionEvent",
                thought=[],
                reasoning_content=None,
                tool_name="task",
                tool_call_id="t1",
                summary="委任",
                action=FakeAction(subagent_type="log-analysis-agent", prompt="ログを時間帯別に数える", description="集計"),
            ),
            fake(
                "ObservationEvent",
                tool_name="task",
                tool_call_id="t1",
                observation=fake("Observation", to_llm_content=[Text("要約: 集計した")]),
            ),
        )
        delegate, result = events
        self.assertEqual(
            (delegate["kind"], delegate["actor"], delegate["title"], delegate["text"]),
            ("delegate", "統括エージェント", "log-analysis-agent", "ログを時間帯別に数える"),
        )
        self.assertEqual((result["kind"], result["actor"], result["text"]), ("result", "log-analysis-agent", "要約: 集計した"))

    def test_task_falls_back_to_action_text(self):
        class Opaque:
            def __str__(self):
                return "TaskAction(内容を読めない形)"

        events = self.feed(
            fake("ActionEvent", thought=[], reasoning_content=None, tool_name="task", tool_call_id="t2", action=Opaque())
        )
        self.assertEqual((events[0]["kind"], events[0]["text"]), ("delegate", "TaskAction(内容を読めない形)"))

    def test_long_result_is_cut_and_secret_is_hidden(self):
        body = "行\n" + "あ" * 3000 + " " + self.SECRET
        events = self.feed(
            fake(
                "ObservationEvent",
                tool_name="terminal",
                tool_call_id="c9",
                observation=fake("Observation", to_llm_content=[Text(body)]),
            ),
            fake("AgentErrorEvent", error=f"認証に失敗した: {self.SECRET}", tool_name="terminal", tool_call_id="c10"),
        )
        result, error = events
        self.assertEqual((result["kind"], result["text"]), ("result", "行"))
        self.assertTrue(result["detail"].startswith("行\nあああ"))
        self.assertIn("2000文字で切った", result["detail"])
        self.assertLess(len(result["detail"]), 2100)
        self.assertEqual((error["kind"], error["title"]), ("error", "terminal でエラー"))
        self.assertEqual(error["text"], "認証に失敗した: （APIキー）")
        self.assertNotIn(self.SECRET, json.dumps(events, ensure_ascii=False))

    def test_conversion_failure_is_reported(self):
        class Broken:
            @property
            def to_llm_content(self):
                raise RuntimeError("壊れている")

        events = self.feed(fake("ObservationEvent", tool_name="terminal", tool_call_id="b", observation=Broken()))
        self.assertEqual(events[0]["kind"], "error")
        self.assertIn("壊れている", events[0]["text"])

    def test_missing_model_is_reported_as_error(self):
        self.engine.start("# 障害受付フォーム\n")
        self.addCleanup(self.engine.close)
        final = self.collector.wait_status({"waiting", "done", "error"})
        self.assertEqual(final["text"], "error")
        events = list(self.collector.events)
        self.assertEqual([e["kind"] for e in events], ["user", "status", "error", "status"])
        self.assertIn("LLM_MODEL", events[2]["text"])
        with self.assertRaises(engines.EngineBusy):
            self.engine.send("続き")


# ---------------------------------------------------------------- 起動時のモード


class ModeTest(unittest.TestCase):
    def test_resolve_mode(self):
        self.assertEqual(server.resolve_mode("practice", {"LLM_API_KEY": "k"}), ("practice", ""))
        self.assertEqual(server.resolve_mode("auto", {}), ("practice", ""))
        with self.assertRaises(server.ModeError):
            server.resolve_mode("openhands", {})

    def test_explicit_openhands_without_key_exits_with_1(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = server.main(["--mode", "openhands"], env={"LLM_MODEL": "some-model"})
        self.assertEqual(code, 1)
        self.assertIn("LLM_API_KEY", stderr.getvalue())


# ---------------------------------------------------------------- HTTP（空きポートで実際に起動する）


class HttpTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runs = Path(tempfile.mkdtemp(prefix="intake-test-runs-"))
        cls.app = server.App(
            "practice",
            runs_dir=cls.runs,
            practice_interval=0,
            quiet=True,
            max_material_bytes=1024,
            max_materials=3,
            keepalive_seconds=0.2,
        )
        cls.httpd = server.make_server(cls.app, HOST, 0)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.app.close()
        cls.thread.join(5)
        shutil.rmtree(cls.runs, ignore_errors=True)

    # --- 道具

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection(HOST, self.port, timeout=10)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            resp = conn.getresponse()
            return resp.status, resp.headers, resp.read()
        finally:
            conn.close()

    def request_without_length(self, path, headers):
        """Content-Length を付けない POST。"""
        conn = http.client.HTTPConnection(HOST, self.port, timeout=10)
        try:
            conn.putrequest("POST", path)
            for key, value in headers.items():
                conn.putheader(key, value)
            conn.endheaders()
            resp = conn.getresponse()
            return resp.status, resp.headers, resp.read()
        finally:
            conn.close()

    def post_json(self, path, data, headers=None):
        merged = {"Content-Type": "application/json"}
        merged.update(headers or {})
        return self.request("POST", path, body=json.dumps(data).encode("utf-8"), headers=merged)

    def create_case(self, answers):
        status, _, raw = self.post_json("/api/cases", {"answers": answers})
        self.assertEqual(status, 201, raw)
        return json_of(raw)["case_id"]

    def read_events(self, case_id, until, last_event_id=None, query=""):
        """SSE を読み、until が真になった出来事までを返す。"""
        headers = {"Accept": "text/event-stream"}
        if last_event_id is not None:
            headers["Last-Event-ID"] = str(last_event_id)
        conn = http.client.HTTPConnection(HOST, self.port, timeout=10)
        resp = None
        events = []
        try:
            conn.request("GET", f"/api/cases/{case_id}/events{query}", headers=headers)
            resp = conn.getresponse()
            self.assertEqual(resp.status, 200)
            self.assertTrue(resp.getheader("Content-Type").startswith("text/event-stream"))
            self.assertEqual(resp.getheader("Cache-Control"), "no-store")
            event_id = None
            while True:
                line = resp.readline().decode("utf-8")
                if not line:
                    self.fail("出来事の途中で接続が閉じた")
                line = line.rstrip("\n")
                if line.startswith("id: "):
                    event_id = int(line[4:])
                elif line.startswith("data: "):
                    event = json.loads(line[6:])
                    self.assertEqual(event["seq"], event_id)
                    events.append(event)
                    if until(event):
                        return events
        finally:
            if resp is not None:
                resp.close()
            conn.close()

    @staticmethod
    def is_status(text):
        return lambda event: event["kind"] == "status" and event["text"] == text

    # --- テスト

    def test_page_and_static_files(self):
        status, headers, body = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertTrue(headers.get("Content-Type").startswith("text/html"))
        self.assertEqual(headers.get("Cache-Control"), "no-store")
        self.assertIn("default-src 'self'", headers.get("Content-Security-Policy"))
        html = body.decode("utf-8")
        self.assertIn('src="/static/app.js"', html)
        self.assertIn('href="/static/style.css"', html)
        self.assertNotRegex(html, r"<script(?![^>]*\bsrc=)")  # インラインのスクリプトがない
        self.assertNotIn("style=", html)
        self.assertNotRegex(html, r"https?://")

        for path, content_type in (("/static/app.js", "text/javascript"), ("/static/style.css", "text/css")):
            with self.subTest(path=path):
                status, headers, body = self.request("GET", path)
                self.assertEqual(status, 200)
                self.assertTrue(headers.get("Content-Type").startswith(content_type))
                self.assertEqual(headers.get("Cache-Control"), "no-store")
                self.assertNotRegex(body.decode("utf-8"), r"https?://")  # 外部を読み込まない
                self.assertNotIn(b".innerHTML", body)

    def test_config(self):
        status, headers, raw = self.request("GET", "/api/config")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("Cache-Control"), "no-store")
        self.assertEqual(json_of(raw), {"mode": "practice", "model": None, "form_version": 2})

    def test_schema_comes_from_plugin(self):
        status, _, raw = self.request("GET", "/api/schema")
        self.assertEqual(status, 200)
        self.assertEqual(json_of(raw), workspace.load_schema())

    def test_requests_outside_static_are_refused(self):
        paths = (
            "/static/../server.py",
            "/static/%2e%2e/server.py",
            "/static/..%2fserver.py",
            "/static/%2e%2e%2fworkspace.py",
            "/static/..%5cserver.py",
            "/static//etc/passwd",
            "/static/",
            "/static/.hidden",
            "/../server.py",
            "/static/../../plugins/it-infra-failure-analysis/README.md",
        )
        for path in paths:
            with self.subTest(path=path):
                status, headers, raw = self.request("GET", path)
                self.assertIn(status, (400, 403, 404))
                self.assertEqual(headers.get("Cache-Control"), "no-store")
                self.assertIn("error", json_of(raw))
                self.assertNotIn(b"ThreadingHTTPServer", raw)

    def test_unknown_case_is_404(self):
        missing = "0" * 32
        requests = (
            ("GET", f"/api/cases/{missing}/events", None),
            ("POST", f"/api/cases/{missing}/start", None),
            ("POST", f"/api/cases/{missing}/messages", b'{"text": "x"}'),
            ("POST", f"/api/cases/{missing}/materials", b"x"),
            ("GET", "/api/cases/not-an-id/events", None),
            ("GET", "/api/unknown", None),
        )
        for method, path, body in requests:
            with self.subTest(method=method, path=path):
                status, headers, raw = self.request(method, path, body=body, headers={"X-Filename": "a.log"})
                self.assertEqual(status, 404)
                self.assertEqual(headers.get("Cache-Control"), "no-store")
                self.assertIsInstance(json_of(raw)["error"], str)

    def test_cross_origin_post_is_403(self):
        before = sorted(p.name for p in self.runs.iterdir())
        for origin in ("http://evil.example", f"http://evil.example:{self.port}", "null"):
            with self.subTest(origin=origin):
                status, _, raw = self.post_json("/api/cases", {"answers": {}}, headers={"Origin": origin})
                self.assertEqual(status, 403)
                self.assertIn("error", json_of(raw))
        self.assertEqual(sorted(p.name for p in self.runs.iterdir()), before)  # 案件を作っていない

        status, _, raw = self.post_json(
            "/api/cases", {"answers": {}}, headers={"Origin": f"http://{HOST}:{self.port}"}
        )
        self.assertEqual(status, 201, raw)

    def test_foreign_host_header_is_403(self):
        status, _, raw = self.request("GET", "/api/config", headers={"Host": "evil.example"})
        self.assertEqual(status, 403)
        self.assertIn("error", json_of(raw))
        status, _, _ = self.request("GET", "/api/config", headers={"Host": f"localhost:{self.port}"})
        self.assertEqual(status, 200)

    def test_bad_json_bodies(self):
        bodies = (
            (b"{not json", 400),
            (b"[1]", 400),
            (b'{"answers": []}', 400),
            (json.dumps({"answers": {"無い項目": "x"}}).encode("utf-8"), 400),
            (json.dumps({"answers": {"現在の状態": "たぶん継続"}}).encode("utf-8"), 400),
            (b'{"answers": {"\xe8\x87\xaa\xe7\x94\xb1\xe8\xa8\x98\xe8\xbf\xb0": "' + b"x" * (1024 * 1024) + b'"}}', 413),
        )
        for body, expected in bodies:
            with self.subTest(body=body[:40]):
                status, _, raw = self.request(
                    "POST", "/api/cases", body=body, headers={"Content-Type": "application/json"}
                )
                self.assertEqual(status, expected)
                self.assertIsInstance(json_of(raw)["error"], str)

        status, _, raw = self.request_without_length("/api/cases", {"Content-Type": "application/json"})
        self.assertEqual(status, 411)
        self.assertIn("error", json_of(raw))

    def test_full_flow(self):
        case_id = self.create_case({"症状": "社外のサイトを開けない\n再起動で直る", "現在の状態": "継続中"})
        self.assertRegex(case_id, r"^[0-9a-f]{32}$")
        base = f"/api/cases/{case_id}"
        root = self.runs / case_id
        self.assertIn(
            "- 症状: 社外のサイトを開けない ／ 再起動で直る",
            (root / "share" / "intake-form.md").read_text(encoding="utf-8"),
        )

        # 開始前は、返信を受け付けない
        status, _, _ = self.post_json(base + "/messages", {"text": "早すぎる"})
        self.assertEqual(status, 409)

        def upload(name, data):
            headers = {"Content-Type": "application/octet-stream", "X-Filename": quote(name)}
            return self.request("POST", base + "/materials", body=data, headers=headers)

        status, _, raw = upload("../../ルーター.log", b"line1\n")
        self.assertEqual((status, json_of(raw)["name"]), (201, "ルーター.log"))
        status, _, raw = upload("ルーター.log", b"line2\n")
        self.assertEqual((status, json_of(raw)["name"]), (201, "ルーター-2.log"))  # 同名は連番。上書きしない

        status, _, _ = upload("big.log", b"x" * 2000)  # このテストの上限は 1024 バイト
        self.assertEqual(status, 413)
        status, _, _ = self.request("POST", base + "/materials", body=b"x")  # ファイル名がない
        self.assertEqual(status, 400)
        status, _, _ = self.request_without_length(base + "/materials", {"X-Filename": "c.log"})
        self.assertEqual(status, 411)

        status, _, raw = upload("C:\\logs\\a.txt", b"a")
        self.assertEqual((status, json_of(raw)["name"]), (201, "a.txt"))
        status, _, _ = upload("b.txt", b"b")  # このテストの上限は 3 件
        self.assertEqual(status, 400)

        materials = root / "materials"
        self.assertEqual(sorted(p.name for p in materials.iterdir()), sorted(["ルーター.log", "ルーター-2.log", "a.txt"]))
        self.assertEqual((materials / "ルーター.log").read_bytes(), b"line1\n")
        self.assertEqual((materials / "ルーター-2.log").read_bytes(), b"line2\n")

        # 開始。二重には始めない
        status, _, _ = self.request("POST", base + "/start")
        self.assertEqual(status, 200)
        status, _, _ = self.request("POST", base + "/start")
        self.assertEqual(status, 409)
        status, _, _ = upload("late.log", b"x")
        self.assertEqual(status, 409)

        events = self.read_events(case_id, self.is_status("waiting"))
        count = len(events)
        self.assertEqual([e["seq"] for e in events], list(range(1, count + 1)))
        self.assertEqual(events[0]["kind"], "user")
        self.assertIn("materials/ に資料 3 件（ルーター.log、ルーター-2.log、a.txt）を置いた。", events[0]["detail"])
        self.assertEqual((events[1]["kind"], events[1]["text"]), ("status", "running"))
        self.assertGreater(count, 6)

        # 途中からの再接続（Last-Event-ID と ?after=）。欠けも重なりもない
        tail = self.read_events(case_id, lambda e: e["seq"] == count, last_event_id=3)
        self.assertEqual(tail, events[3:])
        tail = self.read_events(case_id, lambda e: e["seq"] == count, query="?after=5")
        self.assertEqual(tail, events[5:])

        # 返信して、完了まで
        status, _, _ = self.post_json(base + "/messages", {"text": "   "})
        self.assertEqual(status, 400)
        status, _, _ = self.post_json(base + "/messages", {"text": "型番はXX-1000"})
        self.assertEqual(status, 200)
        more = self.read_events(case_id, self.is_status("done"), last_event_id=count)
        self.assertEqual([e["seq"] for e in more], list(range(count + 1, count + 1 + len(more))))
        self.assertEqual((more[0]["kind"], more[0]["text"]), ("user", "型番はXX-1000"))
        self.assertEqual(sum(e["kind"] == "delegate" for e in more), len(PRACTICE_DELEGATES))

        status, _, _ = self.post_json(base + "/messages", {"text": "完了後の返信"})
        self.assertEqual(status, 409)

    def test_reply_while_running_is_409(self):
        self.app.practice_interval = 0.3  # 次に作る案件だけ、ゆっくり流す
        try:
            case_id = self.create_case({})
        finally:
            self.app.practice_interval = 0
        base = f"/api/cases/{case_id}"
        status, _, _ = self.request("POST", base + "/start")
        self.assertEqual(status, 200)
        status, _, raw = self.post_json(base + "/messages", {"text": "実行中の返信"})
        self.assertEqual(status, 409)
        self.assertIn("error", json_of(raw))

    def test_sse_sends_keepalive_comment(self):
        case_id = self.create_case({})  # 始めていない案件。出来事はまだ無い
        conn = http.client.HTTPConnection(HOST, self.port, timeout=10)
        resp = None
        try:
            conn.request("GET", f"/api/cases/{case_id}/events")
            resp = conn.getresponse()
            self.assertEqual(resp.status, 200)
            lines = []
            while len(lines) < 20:
                line = resp.readline()
                if not line:
                    break
                lines.append(line)
                if line.startswith(b":"):
                    break
            self.assertTrue(lines and lines[-1].startswith(b":"), lines)
            self.assertFalse(any(line.startswith(b"data:") for line in lines))
        finally:
            if resp is not None:
                resp.close()
            conn.close()


# ---------------------------------------------------------------- OpenHands 用エンジン（SDKがある場合だけ）


class OpenHandsEngineTest(unittest.TestCase):
    def setUp(self):
        available, reason = engines.openhands_available()
        if not available:
            self.skipTest(reason)
        try:
            from openhands.sdk.testing import TestLLM  # noqa: F401
        except ImportError as exc:
            self.skipTest(f"openhands.sdk.testing を import できない（{exc}）")

    def test_run_with_test_llm(self):
        from openhands.sdk.llm import Message, MessageToolCall, TextContent
        from openhands.sdk.subagent.registry import get_registered_agent_definitions
        from openhands.sdk.testing import TestLLM

        runs = temp_dir(self)
        markdown = workspace.build_form_markdown(workspace.load_schema(), {"症状": "社外のサイトを開けない"})
        root = workspace.prepare_workspace(workspace.new_case_id(), markdown, runs_dir=runs)
        note = root / "share" / "note.md"

        llm = TestLLM.from_messages(
            [
                Message(
                    role="assistant",
                    content=[TextContent(text="申告を記録します。")],
                    reasoning_content="フォームが届いた。まず原文を記録する。",
                    tool_calls=[
                        MessageToolCall(
                            id="c1",
                            name="file_editor",
                            arguments=json.dumps({"command": "create", "path": str(note), "file_text": "x\n"}),
                            origin="completion",
                        )
                    ],
                ),
                Message(role="assistant", content=[TextContent(text="記録しました。")]),
            ]
        )

        collector = Collector()
        engine = engines.OpenHandsEngine(collector, workspace_dir=root, plugin_dir=workspace.PLUGIN_DIR, llm=llm)
        self.addCleanup(engine.close)
        engine.start(markdown)
        final = collector.wait_status({"waiting", "done", "error"}, timeout=180)

        events = list(collector.events)
        dump = json.dumps(events, ensure_ascii=False, indent=1)
        self.assertEqual(final["text"], "waiting", dump)
        self.assertEqual(events[-1], final, dump)  # 最後が status=waiting
        self.assertEqual([e["seq"] for e in events], list(range(1, len(events) + 1)), dump)

        kinds = [e["kind"] for e in events]
        for kind in ("thought", "action", "result", "message"):
            self.assertIn(kind, kinds, dump)
        order = [kinds.index(kind) for kind in ("thought", "action", "result", "message")]
        self.assertEqual(order, sorted(order), dump)  # thought → action → result → message の順

        thoughts = [e["text"] for e in events if e["kind"] == "thought"]
        self.assertIn("フォームが届いた。まず原文を記録する。", thoughts, dump)
        self.assertIn("申告を記録します。", thoughts, dump)
        self.assertEqual(len(thoughts), len(set(thoughts)), dump)  # 同じ文章を二重に流さない
        self.assertIn("記録しました。", [e["text"] for e in events if e["kind"] == "message"], dump)

        self.assertTrue(note.is_file(), dump)  # 道具が実際に動き、ファイルが作られる
        self.assertNotIn(str(root), dump)  # 絶対パスは「（作業フォルダ）」に置き換わる

        definitions = get_registered_agent_definitions()
        if isinstance(definitions, dict):
            registered = set(definitions)
        else:
            registered = {getattr(d, "name", d) for d in definitions}
        expected = {p.stem for p in (workspace.PLUGIN_DIR / "agents").glob("*.md")}
        self.assertEqual(len(expected), 10)
        self.assertLessEqual(expected, registered, sorted(str(n) for n in registered))


if __name__ == "__main__":
    unittest.main()
