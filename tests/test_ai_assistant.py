"""AI-assistenten: verktygen mot en riktig plan, och samtalet mot en påhittad tjänst på den egna datorn. Ingen riktig AI
anropas: svaren är skrivna i förväg."""
import json
import sys
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from plan_case import INSIDE, LEFT, PLAN, pump  # noqa: E402
from test_toolbar import GuiCase  # noqa: E402

from qgis.core import QgsNetworkAccessManager  # noqa: E402
from rita_detaljplan.core import ai_client  # noqa: E402
from rita_detaljplan.core.ai_tools import TOOLS, PlanTools, ToolError  # noqa: E402
from rita_detaljplan.core import catalog as cat  # noqa: E402
from rita_detaljplan.gui.chat_panel import ChatPanel  # noqa: E402
from rita_detaljplan.gui.plan_toolbar import PlanToolBar  # noqa: E402


def events(blocks, reason):
    """Ett svar i den form tjänsten strömmar det."""
    yield {"type": "message_start", "message": {"usage": {"input_tokens": 10}}}
    for i, block in enumerate(blocks):
        if block["type"] == "text":
            start, deltas = {"type": "text", "text": ""}, [{"type": "text_delta", "text": block["text"]}]
        elif block["type"] == "thinking":
            start, deltas = {"type": "thinking", "thinking": ""}, [{"type": "signature_delta", "signature": block["signature"]}]
        else:
            text = json.dumps(block["input"])
            start = {**block, "input": {}}
            deltas = [{"type": "input_json_delta", "partial_json": part} for part in (text[:5], text[5:])]
        yield {"type": "content_block_start", "index": i, "content_block": start}
        for delta in deltas:
            yield {"type": "content_block_delta", "index": i, "delta": delta}
        yield {"type": "content_block_stop", "index": i}
    yield {"type": "message_delta", "delta": {"stop_reason": reason}, "usage": {"output_tokens": 5}}
    yield {"type": "message_stop"}


class FakeAi:
    """``script``: en funktion per fråga, som får frågan och ger (block, stop_reason) eller (status, felkropp)."""

    def __init__(self, script, delay=0.0):
        self.requests, self.headers = [], []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.requests.append(body)
                outer.headers.append(dict(self.headers.items()))
                first, second = script[len(outer.requests) - 1](body)
                if isinstance(first, int):
                    self.send_response(first)
                    self.end_headers()
                    self.wfile.write(json.dumps(second).encode())
                    return
                self.send_response(200)
                self.send_header("content-type", "text/event-stream")
                self.end_headers()
                for event in events(first, second):
                    try:
                        self.wfile.write(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode())
                        self.wfile.flush()
                    except OSError:  # frågan stoppades
                        return
                    time.sleep(delay)

            def log_message(self, *_):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1/messages"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def use(name, **data):
    return {"type": "tool_use", "id": f"toolu_{name}_{time.monotonic_ns()}", "name": name, "input": data}


def text(value):
    return [{"type": "text", "text": value}], "end_turn"


class AiCase(GuiCase):
    def setUp(self):
        super().setUp()
        self.toolbar = PlanToolBar(self.iface, self.controller, lambda: self.catalog)
        self.addCleanup(pump)
        self.addCleanup(self.toolbar.deleteLater)
        self.addCleanup(self.toolbar.undo_actions.close)
        self.controller.start_editing()
        self.tools = PlanTools(self.controller, lambda: self.catalog)
        self.settle()

    def settle(self):
        for _ in range(5):
            pump()

    def run_tool(self, name, **data):
        with self.tools.listening():
            finish = self.tools.start(name, data)
            self.settle()
            return finish()

    def reference(self, answer):
        return answer.split(": ", 1)[1].split(" ", 1)[0]

    def entry(self, answer):
        return answer.splitlines()[0].split(" | ")[0]


class ToolTests(AiCase):
    def test_every_tool_has_a_method_and_only_known_input_is_accepted(self):
        for tool in TOOLS:
            self.assertTrue(callable(getattr(self.tools, "_" + tool["name"])))
        for name, data in (("spara", {}), ("rita", {"sort": "anvandning"}), ("las_planen", {"fil": "x"}),
                           ("rita", {"sort": "anvandning", "koordinater": "0 0"}),
                           ("fyll_resten", {"sort": "anvandning", "x": True, "y": 1}), ("las_planen", None)):
            with self.assertRaises(ToolError, msg=name):
                self.tools.start(name, data)

    def test_a_use_is_clipped_to_the_plan_area_and_the_answer_says_so(self):
        self.draw("detaljplan", PLAN)
        answer = self.run_tool("rita", sort="anvandning", koordinater=[[50, 0], [150, 0], [150, 100], [50, 100]])
        self.assertIn("5000.0 m2", answer)
        self.assertIn("Att tänka på", answer)
        self.assertEqual(self.warnings, [], "reglernas meddelanden går till AI:n, inte till meddelandefältet")

    def test_nothing_is_drawn_without_an_edit_session_or_outside_the_hierarchy(self):
        with self.assertRaisesRegex(ToolError, "planområdet först"):
            self.run_tool("rita", sort="anvandning", koordinater=[[0, 0], [10, 0], [10, 10]])
        for layer in self.layers.values():
            layer.rollBack()
        with self.assertRaisesRegex(ToolError, "pennan"):
            self.run_tool("rita", sort="planomrade", koordinater=[[0, 0], [10, 0], [10, 10]])

    def test_an_area_the_rules_reject_is_an_error(self):
        self.draw("detaljplan", PLAN)
        with self.assertRaises(ToolError):
            self.run_tool("rita", sort="anvandning", koordinater=[[500, 0], [510, 0], [510, 10]])
        self.assertEqual(self.features("anvandning_yta"), [])

    def test_the_strip_and_the_inner_area_share_the_use_between_them(self):
        self.draw("detaljplan", PLAN)
        area = self.draw("anvandning_yta", LEFT)
        reference = f"anvandning_yta:{area.id()}"
        inner = self.run_tool("rita_indragen", yta=reference, avstand=4.5, **{"del": "inre"})
        self.assertIn(f"{41 * 91:.1f} m2", inner)
        strip = self.run_tool("rita_indragen", yta=reference, avstand=4.5, **{"del": "kant"})
        self.assertIn(f"{5000 - 41 * 91:.1f} m2", strip)

    def test_only_its_own_areas_can_be_removed(self):
        self.draw("detaljplan", PLAN)
        own = self.reference(self.run_tool("rita", sort="anvandning", koordinater=[[0, 0], [20, 0], [20, 20]]))
        users = self.draw("anvandning_yta", "MultiPolygon(((50 0, 100 0, 100 100, 50 100, 50 0)))")
        with self.assertRaisesRegex(ToolError, "användaren ritat"):
            self.run_tool("ta_bort", yta=f"anvandning_yta:{users.id()}")
        self.run_tool("ta_bort", yta=own)
        self.assertEqual([f.id() for f in self.features("anvandning_yta")], [users.id()])

    def test_an_assignment_needs_a_real_provision_with_its_values(self):
        self.draw("detaljplan", PLAN)
        area = self.draw("anvandning_yta", LEFT)
        reference = f"anvandning_yta:{area.id()}"
        with self.assertRaisesRegex(ToolError, "finns inte i katalogen"):
            self.run_tool("tilldela", yta=reference, bestammelse="påhittad")
        found = self.entry(self.run_tool("sok_bestammelse", text="bostäder", yta=reference))
        self.assertIn("Bostäder", self.run_tool("tilldela", yta=reference, bestammelse=found))
        prop = self.draw("egenskap_yta", INSIDE)
        height = next(e for e in self.controller.entries_for(self.catalog, "egenskap_yta", prop.id())
                      if [v.datatype for v in e.variables] == ["decimaltal"])
        with self.assertRaises(ToolError):
            self.run_tool("tilldela", yta=f"egenskap_yta:{prop.id()}", bestammelse=height.id, varden=["hög"])
        self.assertEqual(self.controller.rows_of("egenskap_yta", prop.id()), [])

    def test_the_overview_tells_what_is_marked_and_what_is_missing(self):
        self.draw("detaljplan", PLAN)
        area = self.draw("anvandning_yta", LEFT)
        self.layers["anvandning_yta"].selectByIds([area.id()])
        answer = self.run_tool("las_planen")
        self.assertIn("täcker 50.0%", answer)
        self.assertRegex(answer, r"anvandning_yta:-?\d+ .*MARKERAD \| saknar bestämmelse")
        self.assertIn("kontroll", TOOLS[-1]["name"])
        self.assertIn("Användning", self.run_tool("kontrollera"))


class ChatTests(AiCase):
    def chat(self, *script, delay=0.0):
        self.fake = FakeAi(script, delay)
        self.addCleanup(self.fake.close)
        panel = ChatPanel(self.canvas, self.tools, self.toolbar.history, self.toolbar._plan_key,
                          self.toolbar.undo_actions.undo, self.fake.url, lambda: "sk-hemlig")
        self.addCleanup(panel.deleteLater)
        self.addCleanup(panel.close_down)
        return panel

    def ask(self, panel, question, wait=20):
        panel.input.setPlainText(question)
        panel.send_or_stop()
        self.wait(panel, wait)

    def wait(self, panel, seconds=20):
        end = time.time() + seconds
        while panel.conversation.busy and time.time() < end:
            pump(0.02)
        self.assertFalse(panel.conversation.busy)
        self.settle()

    def drawing(self, _body):
        return [{"type": "thinking", "signature": "abc"},
                use("rita", sort="anvandning", koordinater=[[0, 0], [40, 0], [40, 100], [0, 100]]),
                use("fyll_resten", sort="anvandning", x=70, y=50)], "tool_use"

    def test_a_question_draws_and_can_be_undone_as_a_whole(self):
        self.draw("detaljplan", PLAN)
        self.settle()
        panel = self.chat(self.drawing, lambda _body: text("Klart, två ytor."))
        self.ask(panel, "Dela planen <b>i två</b>")
        self.assertEqual(sorted(round(f.geometry().area()) for f in self.features("anvandning_yta")), [4000, 6000])
        shown = panel.log.toPlainText()
        self.assertIn("Dela planen <b>i två</b>", shown)
        self.assertIn("Klart, två ytor.", shown)
        # andra frågan har hela samtalet, med AI:ns block oförändrade och ett svar per verktyg
        messages = self.fake.requests[1]["messages"]
        self.assertEqual([m["role"] for m in messages], ["user", "assistant", "user"])
        self.assertEqual(messages[1]["content"][0], {"type": "thinking", "thinking": "", "signature": "abc"})
        self.assertEqual([r["tool_use_id"] for r in messages[2]["content"]], [b["id"] for b in messages[1]["content"][1:]])
        self.assertTrue(panel.undo_button.isEnabled())
        panel.undo_answer()
        self.settle()
        self.assertEqual(self.features("anvandning_yta"), [])
        self.assertEqual(len(self.features("detaljplan")), 1, "det som fanns före frågan finns kvar")
        self.assertFalse(panel.undo_button.isEnabled())

    def test_a_failed_tool_goes_back_to_the_ai(self):
        panel = self.chat(self.drawing, lambda _body: text("Rita planområdet först."))
        self.ask(panel, "Dela planen")
        results = self.fake.requests[1]["messages"][2]["content"]
        self.assertTrue(all(r["is_error"] for r in results))

    def test_the_key_is_sent_as_a_header_and_never_in_the_question(self):
        panel = self.chat(lambda _body: text("Hej"))
        self.ask(panel, "Hej")
        headers = {k.lower(): v for k, v in self.fake.headers[0].items()}
        self.assertEqual(headers["x-api-key"], "sk-hemlig")
        self.assertNotIn("sk-hemlig", json.dumps(self.fake.requests))

    def test_an_error_is_explained_and_the_next_question_works(self):
        panel = self.chat(lambda _body: (401, {"error": {"message": "invalid x-api-key"}}), lambda _body: text("Hej"))
        self.ask(panel, "Ett")
        self.assertIn("godtar inte nyckeln", panel.log.toPlainText())
        self.ask(panel, "Två")
        self.assertEqual([m["content"] for m in self.fake.requests[1]["messages"]], ["Två"])

    def test_an_answer_that_is_cut_off_draws_nothing(self):
        self.draw("detaljplan", PLAN)
        panel = self.chat(lambda body: (self.drawing(body)[0], "max_tokens"))
        self.ask(panel, "Dela planen")
        self.assertEqual(self.features("anvandning_yta"), [])

    def test_stopping_ends_the_question_at_once(self):
        self.draw("detaljplan", PLAN)
        panel = self.chat(self.drawing, delay=0.3)
        panel.input.setPlainText("Dela planen")
        panel.send_or_stop()
        pump(0.5)
        panel.send_or_stop()
        self.assertFalse(panel.conversation.busy)
        pump(3)
        self.assertEqual(self.features("anvandning_yta"), [])
        self.assertIn(ai_client.STOPPED, panel.log.toPlainText())

    def test_a_slow_answer_survives_the_network_timeout(self):
        before = QgsNetworkAccessManager.timeout()
        self.addCleanup(QgsNetworkAccessManager.setTimeout, before)
        QgsNetworkAccessManager.setTimeout(1500)
        panel = self.chat(lambda _body: text("Till slut"), delay=0.6)  # sex händelser, tillsammans över tre sekunder
        self.ask(panel, "Hej")
        self.assertIn("Till slut", panel.log.toPlainText())

    def test_the_button_opens_and_closes_the_panel_on_the_canvas(self):
        self.addCleanup(self.toolbar.close_chat)
        self.assertTrue(self.toolbar.act_ai.isEnabled())
        self.toolbar.toggle_chat()
        self.assertFalse(self.toolbar.chat.isHidden())
        self.assertIs(self.toolbar.chat.parent(), self.canvas)
        self.toolbar.toggle_chat()
        self.assertTrue(self.toolbar.chat.isHidden())


if __name__ == "__main__":
    unittest.main()
