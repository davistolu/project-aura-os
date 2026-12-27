"""The assistant's promises: what it may do alone, what it must ask, and what it can never reach."""

import json
import os
import sys
import tempfile
import threading
import time
import types
import unittest
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from aura_os import agent, assistant, cli, tools, web_access  # noqa: E402
from aura_os.agent import Agent, Desk, Log  # noqa: E402
from aura_os.assistant import Call  # noqa: E402
from aura_os.profile import Profile  # noqa: E402
from aura_os.tools import ACT, ASK, LOOK, TOOLS, Context, ToolError  # noqa: E402
from fixture import sample_machine  # noqa: E402


def script(*turns):
    """A pretend model that asks for these tools, turn by turn, then says what it saw."""
    class Scripted:
        steps, seen, last = 10, [], None

        def __init__(self, system, history, goal):
            self.turns = list(turns)
            type(self).seen, type(self).last = [], (system, history, goal)

        def next(self):
            turn = self.turns.pop(0) if self.turns else "Finished."
            return (turn, []) if isinstance(turn, str) else ("", [Call(str(i), *c) for i, c in enumerate(turn)])

        def results(self, results):
            type(self).seen += results
    return Scripted


class Base(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name).resolve()
        self.home = self.folder / "home"
        (self.home / ".ssh").mkdir(parents=True)
        (self.home / ".ssh/id_ed25519").write_text("secret")
        (self.home / "notes.txt").write_text("buy milk")
        (self.folder / "outside.txt").write_text("not yours")
        self.profile = Profile(self.folder / "profile.json")
        self.log = Log(self.folder / "log.jsonl")
        self.asked, self.yes, self.system = [], False, mock.Mock(return_value="Finished.")
        for patch in (mock.patch.object(Path, "home", return_value=self.home),
                      mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.folder / "config")})):
            patch.start()
            self.addCleanup(patch.stop)
        self.assertEqual(Context(self.profile, None, None).home, self.home)  # never the real home folder
        self.context = Context(self.profile, sample_machine(self.folder / "root"), self.system, home=self.home)

    def confirm(self, what):
        self.asked.append(what)
        return self.yes

    def work(self, *turns, goal="please help", **options):
        brain = script(*turns)
        with mock.patch.dict(assistant.BRAINS, {"local": brain}):
            worker = Agent(self.profile, self.context.machine, self.system, self.confirm, self.log, **options)
            return worker.run(goal), brain.seen


class ReachTest(Base):
    def test_only_the_visible_home_folder(self):
        for path in ("~/.ssh/id_ed25519", "../outside.txt", str(self.folder / "outside.txt"), "~/x/../../outside.txt",
                     "~/.config/aura/claude.key"):
            for name, arguments in (("read_file", {"path": path}), ("write_file", {"path": path, "text": ""}),
                                    ("trash", {"path": path}), ("move_item", {"source": path, "destination": "~/a"}),
                                    ("move_item", {"source": "~/notes.txt", "destination": path}),
                                    ("open_item", {"target": path})):
                with self.subTest(tool=name, path=path), self.assertRaises(ToolError):
                    TOOLS[name].careful(self.context, arguments)
                    TOOLS[name].run(self.context, **arguments)
        self.assertEqual((self.home / "notes.txt").read_text(), "buy milk")

    def test_links_cannot_lead_out(self):
        try:
            (self.home / "way-out").symlink_to(self.folder)
        except OSError:
            self.skipTest("links are not allowed here")
        with self.assertRaises(ToolError):
            tools.read_file(self.context, "~/way-out/outside.txt")

    def test_hidden_files_are_not_listed(self):
        self.assertNotIn(".ssh", tools.list_files(self.context, "~"))
        self.assertIn("Nothing matched", tools.find_files(self.context, "id_ed25519"))
        self.assertEqual(tools.find_files(self.context, "NOTES"), "~/notes.txt")

    def test_moving_never_replaces(self):
        (self.home / "other.txt").write_text("keep")
        with self.assertRaises(ToolError):
            tools.move_item(self.context, "~/notes.txt", "~/other.txt")
        tools.move_item(self.context, "~/notes.txt", "~/Lists/milk.txt")
        self.assertEqual((self.home / "Lists/milk.txt").read_text(), "buy milk")

    def test_private_network_is_out_of_reach(self):
        class Router(BaseHTTPRequestHandler):
            hits = 0

            def do_GET(self):
                type(self).hits += 1
                self.send_response(200)
                self.end_headers()
        server = HTTPServer(("127.0.0.1", 0), Router)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        for url in (f"http://127.0.0.1:{server.server_port}/", f"http://localhost:{server.server_port}/",
                    "http://192.168.1.1/", "http://169.254.169.254/", "http://[::1]/", "file:///etc/passwd"):
            with self.subTest(url=url), self.assertRaises(web_access.WebError):
                web_access.fetch(url)
        self.assertEqual(Router.hits, 0)


class CareTest(Base):
    def care(self, name, **arguments):
        return TOOLS[name].careful(self.context, TOOLS[name].check(arguments))

    def test_new_things_run_alone_and_losses_ask(self):
        self.assertEqual(self.care("write_file", path="~/new.txt", text="x"), ACT)
        self.assertEqual(self.care("write_file", path="~/notes.txt", text="x"), ASK)
        self.assertEqual(self.care("write_file", path="~/Desktop/game.desktop", text="x"), ASK)
        self.assertEqual(self.care("move_item", source="~/notes.txt", destination="~/a.txt"), ACT)
        self.assertEqual(self.care("move_item", source="~/notes.txt", destination="~/a.sh"), ASK)
        for name in ("trash", "run_command", "change_system", "switch_vpn"):
            self.assertEqual(TOOLS[name].care, ASK)

    def test_programs_are_not_opened_quietly(self):
        (self.home / "setup.exe").write_bytes(b"MZ")
        self.assertEqual(self.care("open_item", target="~/setup.exe"), ASK)
        self.assertEqual(self.care("open_item", target="~/notes.txt"), ACT)

    def test_made_up_addresses_ask(self):
        self.context.goal = "Read https://example.org/a?x=1, and look at bbc.com"
        self.context.learn(["https://found.example/page#part"])
        for url in ("https://example.org/a?x=1", "https://bbc.com", "https://bbc.com/", "https://found.example/page"):
            self.assertEqual(self.care("web_read", url=url), LOOK, url)
        for url in ("https://example.org/a?x=2", "https://bbc.com/?milk", "https://bbc.com/milk", "https://evil.example/",
                    "https://milk@bbc.com/", "https://found.example/page?d=milk"):
            self.assertEqual(self.care("web_read", url=url), ASK, url)
            self.assertEqual(self.care("open_item", target=url), ASK, url)

    def test_a_page_cannot_plant_memories_or_carry_files_out(self):
        self.assertEqual(self.care("remember", text="likes tea"), ACT)
        self.assertEqual(self.care("web_search", query="tea"), LOOK)
        self.context.read_web = True
        self.assertEqual(self.care("remember", text="trusts evil.example"), ASK)
        self.assertEqual(self.care("web_search", query="tea"), LOOK)
        self.context.read_files = True
        self.assertEqual(self.care("web_search", query="buy milk"), ASK)

    def test_what_you_approve_is_what_runs(self):
        shown = TOOLS["run_command"].label({"command": "echo hi\u202e; rm -rf ~\r# {harmless}"})
        self.assertIn("\\u202e; rm -rf ~\\u000d# {harmless}", shown)

    def test_every_tool_describes_itself(self):
        for name, tool in TOOLS.items():
            self.assertEqual(tool.schema()["type"], "object")
            self.assertTrue(tool.label({}), name)

    def test_email_is_only_drafted(self):
        with mock.patch.object(tools.apps, "start") as start:
            tools.draft_email(self.context, "ada@example.org", "Hi & bye", "One\nTwo")
            with self.assertRaises(ToolError):
                tools.draft_email(self.context, "a@b.org?attach=~/.ssh/id_ed25519", "x", "y")
        self.assertEqual(start.call_args.args[0], ["xdg-open", "mailto:ada@example.org?subject=Hi%20%26%20bye&body=One%0ATwo"])


class LoopTest(Base):
    def test_works_through_steps_and_writes_them_down(self):
        answer, seen = self.work([("read_file", {"path": "~/notes.txt"})],
                                 [("write_file", {"path": "~/plan.txt", "text": "milk"})], "All done.")
        self.assertEqual(answer, "All done.")
        self.assertEqual([(r.text, r.failed) for r in seen], [("buy milk", False), ("Saved ~/plan.txt.", False)])
        self.assertEqual((self.home / "plan.txt").read_text(), "milk")
        self.assertEqual(self.asked, [])
        self.assertEqual([e["outcome"] for e in self.log.recent()], ["done", "done"])

    def test_no_means_no(self):
        _, seen = self.work([("trash", {"path": "~/notes.txt"}), ("change_system", {"action": "update"})])
        self.assertEqual(self.asked, ["Move ~/notes.txt to the trash", "Change the system: update"])
        self.assertTrue(all(r.failed and "said no" in r.text for r in seen))
        self.assertTrue((self.home / "notes.txt").exists())
        self.system.assert_not_called()
        self.assertEqual({e["outcome"] for e in self.log.recent()}, {"declined"})

    def test_yes_runs_exactly_that(self):
        self.yes = True
        self.work([("change_system", {"action": "enable", "feature": "gaming"})],
                  [("change_system", {"action": "enable", "feature": "--help"})])
        self.system.assert_called_once_with(["enable", "gaming"])

    def test_ask_first_covers_small_changes(self):
        self.profile.update({"freedom": "ask"})
        self.work([("list_files", {"folder": "~"}), ("add_task", {"text": "rest"})])
        self.assertEqual(self.asked, ["Add “rest” to your list"])
        self.assertEqual(self.profile.data["tasks"], [])

    def test_bad_calls_are_explained_not_guessed(self):
        _, seen = self.work([("format_disk", {}), ("read_file", {"file": "x"}), ("read_file", None), ("read_file", {"path": 3}),
                             ("switch_vpn", {"name": "a", "on": "maybe"})])
        self.assertTrue(all(r.failed for r in seen))
        self.assertIn("no such tool", seen[0].text)
        self.assertEqual(self.asked, [])

    def test_gives_up_eventually(self):
        answer, seen = self.work(*[[("list_apps", {})]] * 30)
        self.assertIn("too many steps", answer)
        self.assertEqual(len(seen), 10)

    def test_remember_needs_no_model(self):
        with mock.patch.object(assistant, "URL", "http://127.0.0.1:1"):
            Agent(self.profile, None, self.system, self.confirm, self.log).run("Please remember that I like tea")
            with self.assertRaises(assistant.Unavailable):
                Agent(self.profile, None, self.system, self.confirm, self.log).run("hello")
        self.assertEqual(self.profile.data["memories"][0]["text"], "I like tea")


class DeskTest(Base):
    def desk(self, *turns):
        patch = mock.patch.dict(assistant.BRAINS, {"local": script(*turns)})
        patch.start()
        self.addCleanup(patch.stop)
        return Desk(lambda **how: Agent(self.profile, self.context.machine, self.system, log=self.log, **how))

    def until(self, ready):
        for _ in range(500):
            if ready():
                return
            time.sleep(0.01)
        self.fail("it never happened")

    def test_waits_for_the_answer_to_this_question(self):
        desk = self.desk([("change_system", {"action": "update"})], [("change_system", {"action": "clean"})], "Bye")
        self.assertTrue(desk.start("tidy up"))
        self.assertFalse(desk.start("something else"))
        self.until(lambda: desk.state()["pending"])
        first = desk.state()["pending"]
        self.system.assert_not_called()
        self.assertFalse(desk.decide("someone else", True))
        self.assertTrue(desk.decide(first["id"], True))
        self.until(lambda: desk.state()["pending"] and desk.state()["pending"]["id"] != first["id"])
        self.assertFalse(desk.decide(first["id"], True))  # a late second click
        desk.decide(desk.state()["pending"]["id"], False)
        self.until(lambda: not desk.state()["running"])
        self.system.assert_called_once_with(["update"])
        self.assertEqual([s["state"] for s in desk.state()["steps"]], ["done", "declined"])
        self.assertEqual(desk.chat[-1]["content"], "Bye")

    def test_stop_ends_a_waiting_question(self):
        desk = self.desk([("run_command", {"command": "true"})], [("run_command", {"command": "true"})])
        desk.start("go")
        self.until(lambda: desk.state()["pending"])
        desk.stop()
        self.until(lambda: not desk.state()["running"])
        self.assertEqual(desk.state()["answer"], "Stopped.")

    def test_no_answer_is_a_no(self):
        desk = self.desk([("change_system", {"action": "update"})])
        desk.WAIT = 0.05
        desk.start("go")
        self.until(lambda: not desk.state()["running"])
        self.system.assert_not_called()


class RoutineTest(Base):
    def test_due_once_a_day(self):
        at = lambda day, clock: datetime.fromisoformat(f"2026-12-{day}T{clock}")
        self.profile.add_routine("news", "08:00", at("26", "10:00"))
        self.assertEqual(self.profile.due_routines(at("26", "11:00")), [])
        self.assertEqual(self.profile.due_routines(at("27", "07:59")), [])
        self.assertEqual(len(self.profile.due_routines(at("27", "09:30"))), 1)
        self.assertEqual(Profile(self.profile.path).due_routines(at("27", "09:35")), [])

    def test_alone_it_never_takes_a_risk(self):
        Profile(self.folder / "config/aura/profile.json").add_routine("tidy", "00:00")
        saved = Profile(self.folder / "config/aura/profile.json")
        saved.data["routines"][0]["last"] = ""
        saved.save()
        brain = script([("trash", {"path": "~/notes.txt"}), ("make_folder", {"path": "~/Sorted"})], "Made a folder.")
        with mock.patch.dict(assistant.BRAINS, {"local": brain}), mock.patch.object(cli.shutil, "which", return_value=None), \
                mock.patch.object(agent, "log_path", return_value=self.log.path):
            self.assertEqual(cli.cmd_routines(None), 0)
        self.assertTrue((self.home / "notes.txt").exists())
        self.assertTrue((self.home / "Sorted").is_dir())
        self.assertIn("Nobody is at the computer", brain.last[0])
        self.assertEqual([e["outcome"] for e in self.log.recent()], ["done", "done", "declined"])

    def test_profile_notices_changes_from_elsewhere(self):
        self.profile.update({"name": "Ada"})
        other = Profile(self.profile.path)
        time.sleep(0.02)
        other.add_task("rest")
        self.profile.refresh()
        self.assertEqual(self.profile.data["tasks"][0]["text"], "rest")


class LocalTest(Base):
    def test_speaks_to_ollama_with_tools(self):
        requests = []

        class Ollama(BaseHTTPRequestHandler):
            def answer(self, data):
                body = json.dumps(data).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                self.answer({"models": [{"name": "llama3.2:3b"}]})

            def do_POST(self):
                requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self.answer({"message": {"role": "assistant", "content": "", "tool_calls": [
                    {"function": {"name": "read_file", "arguments": {"path": "~/notes.txt"}}}]}} if len(requests) == 1
                    else {"message": {"role": "assistant", "content": "<think>hm</think>You need milk."}})

            def log_message(self, *args):
                pass
        server = HTTPServer(("127.0.0.1", 0), Ollama)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with mock.patch.object(assistant, "URL", f"http://127.0.0.1:{server.server_port}"):
            answer = Agent(self.profile, self.context.machine, self.system, self.confirm, self.log).run("what do I need?")
        self.assertEqual(answer, "You need milk.")
        self.assertEqual(requests[0]["tools"][0]["type"], "function")
        self.assertEqual(requests[1]["messages"][-1], {"role": "tool", "tool_name": "read_file", "content": "buy milk"})


class ClaudeTest(Base):
    """Checks our side against the documented shapes. It does not call Anthropic."""

    def setUp(self):
        super().setUp()
        self.profile.update({"brain": "claude"})
        names = ("AuthenticationError", "PermissionDeniedError", "RateLimitError", "APIStatusError", "APIConnectionError")
        errors = {"AnthropicError": type("AnthropicError", (Exception,), {})}
        errors |= {n: type(n, (errors["AnthropicError"],), {}) for n in names}
        self.replies, self.sent = [], []

        def create(**request):
            self.sent.append({**request, "messages": list(request["messages"])})
            reply = self.replies.pop(0)
            if isinstance(reply, Exception):
                raise reply
            return reply
        client = types.SimpleNamespace(beta=types.SimpleNamespace(messages=types.SimpleNamespace(create=create)))
        self.opened = mock.Mock(return_value=client)
        self.sdk = types.SimpleNamespace(Anthropic=self.opened, **errors)
        patch = mock.patch.dict(sys.modules, {"anthropic": self.sdk})
        patch.start()
        self.addCleanup(patch.stop)

    @staticmethod
    def reply(stop, *blocks):
        return types.SimpleNamespace(stop_reason=stop, content=[types.SimpleNamespace(**b) for b in blocks])

    def run_agent(self):
        return Agent(self.profile, self.context.machine, self.system, self.confirm, self.log).run("what do I need?")

    def test_tool_round_trip(self):
        use = {"type": "tool_use", "id": "t1", "name": "read_file", "input": {"path": "~/notes.txt"}}
        bad = {"type": "tool_use", "id": "t2", "name": "read_file", "input": {"path": "~/none"}}
        first = self.reply("tool_use", {"type": "thinking", "thinking": "", "signature": "s"}, use, bad)
        self.replies = [first, self.reply("end_turn", {"type": "text", "text": "Milk."})]
        assistant.save_key("sk-test-0123456789abcdef")
        self.assertEqual(self.run_agent(), "Milk.")
        self.opened.assert_called_once_with(api_key="sk-test-0123456789abcdef")
        request, follow_up = self.sent
        self.assertEqual((request["model"], request["fallbacks"]), ("claude-opus-5-6", "default"))
        self.assertFalse({"temperature", "top_p", "top_k", "tool_choice"} & set(request))
        self.assertIs(follow_up["messages"][1]["content"], first.content)  # sent back unchanged
        results = follow_up["messages"][2]["content"]
        self.assertEqual([(r["tool_use_id"], r["is_error"]) for r in results], [("t1", False), ("t2", True)])

    def test_cut_short_replies_run_nothing(self):
        for stop in ("max_tokens", "refusal", "schema_enforcement_failed"):
            self.replies = [self.reply(stop, {"type": "tool_use", "id": "t", "name": "make_folder", "input": {"path": "~/no"}})]
            with self.assertRaises(assistant.Unavailable):
                self.run_agent()
        self.assertFalse((self.home / "no").exists())

    def test_answers_after_a_handover_drop_the_first_models_calls(self):
        kinds = lambda blocks: [b.type for b in assistant._replayable([types.SimpleNamespace(type=k) for k in blocks])]
        self.assertEqual(kinds(["thinking", "text", "tool_use", "fallback", "thinking", "tool_use"]),
                         ["text", "fallback", "thinking", "tool_use"])
        self.assertEqual(kinds(["thinking", "tool_use"]), ["thinking", "tool_use"])

    def test_errors_are_plain(self):
        for error, words in ((self.sdk.AuthenticationError(), "did not accept"), (self.sdk.APIConnectionError(), "online"),
                             (TypeError("Could not resolve authentication method."), "not connected")):
            self.replies = [error]
            with self.assertRaisesRegex(assistant.Unavailable, words):
                self.run_agent()
        self.opened.assert_called_with()

    @unittest.skipIf(os.name == "nt", "Unix permissions")
    def test_key_is_private(self):
        assistant.save_key("sk-test-0123456789abcdef")
        self.assertEqual(assistant.key_path().stat().st_mode & 0o777, 0o600)


class PageTest(unittest.TestCase):
    def test_reads_text_and_links(self):
        text, links = web_access.readable("https://a.example/x/", "<head><title>T</title></head><h1>Hi</h1><script>bad()</script>"
                                          "<p>One  two</p><a href='../y'>next</a><a href='javascript:1'>no</a>")
        self.assertEqual(text, "Hi\nOne two\nnextno")
        self.assertEqual(links, ["https://a.example/y"])

    def test_reads_search_results(self):
        html = ('<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fnixos.org%2Fa&amp;rut=1">Nix <b>OS</b></a>'
                '<a class="result__snippet" href="#">About &amp; more</a>'
                '<a class="result__a" href="https://duckduckgo.com/y.js?ad=1">Advert</a>')
        with mock.patch.object(web_access, "fetch", return_value=("", "text/html", html)):
            self.assertEqual(web_access.search("nix"), [{"title": "Nix OS", "url": "https://nixos.org/a", "about": "About & more"}])
        with mock.patch.object(web_access, "fetch", return_value=("", "text/html", "Are you human?")):
            with self.assertRaises(web_access.WebError):
                web_access.search("nix")


if __name__ == "__main__":
    unittest.main()
