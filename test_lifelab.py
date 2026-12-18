import json
import os
import tempfile
import threading
import unittest
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

from lifelab.__main__ import advance, questions
from lifelab.policy import MODELS, Gateway, encode, rule, validate
from lifelab.world import Ledger, catches, contact, new_world, observation, step


class TownTests(unittest.TestCase):
    def test_payment(self):
        cash = {"p": 60, "care": 0, "bus": 0, "shop": 0, "boss": 112, "rent": 0}
        book = Ledger(cash)
        for key, value in [
            ("care", 18),
            ("care", 18),
            ("bus", 6),
            ("shop", 11),
            ("rent", 20),
        ]:
            book.pay(key, "p", key, value)
        book.pay("wage", "boss", "p", 112)
        self.assertEqual(cash["p"], 117)
        self.assertEqual(sum(cash.values()), 172)
        with self.assertRaises(ValueError):
            book.pay("bad", "p", "rent", 118)

    def test_schedule(self):
        self.assertFalse(catches(1320, 20, 1330))
        self.assertTrue(catches(1320, 20, 1350))
        w = new_world(20, 42)
        w["care_slots"] = 0
        record = step(w)
        for e in record["events"].values():
            self.assertEqual(sum(end - start for start, end, _ in e["calendar"]), 1440)
            self.assertEqual(e["plan"]["care"], 0)
        self.assertEqual(record["production"], record["sold"] + 20 + record["closing"])

    def test_consent(self):
        p, q = {"ties": {}}, {"ties": {}}
        for i in range(1, 4):
            contact(p, "q", i, "work")
            contact(q, "p", i, "work")
        self.assertFalse(p["ties"]["q"][5])
        for day in (4, 5):
            contact(p, "q", day, "social")
            contact(q, "p", day, "social", False)
        self.assertTrue(p["ties"]["q"][5])
        self.assertFalse(q["ties"]["p"][5])
        self.assertEqual(q["ties"]["p"][2], 50)

    def test_private(self):
        w = new_world(10, 4)
        a = observation(w, "p001", "p002", 1, True)
        w["cash"]["p002"] += 400
        contact(w["people"]["p002"], "p001", 1, "social")
        self.assertEqual(a, observation(w, "p001", "p002", 1, True))

    def test_restart(self):
        w = new_world(20, 43)
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)
            advance(w, "A", 3, [], None, path)
            resumed = advance(w, "A", 7, [], None, path)
            expected = deepcopy(w)
            for _ in range(7):
                step(expected)
            self.assertEqual(resumed, expected)
            self.assertEqual(w["friends"], [])


def reply(body):
    obs = json.loads(body["messages"][1]["content"])
    return {
        "model": body["model"],
        "usage": {"prompt_tokens": 900, "completion_tokens": 200},
        "choices": [
            {
                "finish_reason": "stop",
                "message": {"content": encode({"scores": rule(obs)})},
            }
        ],
    }


class LocalServer(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.inputs.append(
            (self.path, payload, self.headers.get("Authorization"))
        )
        self.send_response(200)
        self.end_headers()
        self.wfile.write(encode(reply(payload)).encode())


class ApiTests(unittest.TestCase):
    def test_three_providers_over_http(self):
        server = HTTPServer(("127.0.0.1", 0), LocalServer)
        server.inputs = []
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            url = f"http://127.0.0.1:{server.server_port}"
            with (
                patch("lifelab.policy.endpoint", return_value=(url, "TEST_SECRET")),
                patch.dict(
                    os.environ, {"TEST_SECRET": "mock-only", "NO_PROXY": "127.0.0.1"}
                ),
            ):
                for provider in MODELS:
                    with tempfile.TemporaryDirectory() as d:
                        g = Gateway(d, provider, 5, limit=200)
                        for i, obs in enumerate(questions()):
                            self.assertEqual(g.score(obs, str(i)), rule(obs))
                        self.assertEqual(g.report()["requests"], 100)
                        self.assertNotIn("mock-only", g.path.read_text())
                        path, body, auth = server.inputs[-1]
                        self.assertEqual(path, "/chat/completions")
                        self.assertEqual(auth, "Bearer mock-only")
                        self.assertEqual(body["model"], MODELS[provider][0])
                        if provider == "qwen":
                            self.assertFalse(body["enable_thinking"])
                        else:
                            self.assertEqual(body["thinking"]["type"], "disabled")
        finally:
            server.shutdown()
            server.server_close()
            worker.join()

    def test_mixed_replay(self):
        with tempfile.TemporaryDirectory() as d:
            g = Gateway(d, "flash", 1, transport=reply)
            seats = ["p000", "p001"]
            a = new_world(10, 4)
            b = deepcopy(a)
            for _ in range(7):
                step(a, "B", g.score, seats)
            replay = Gateway(d, "flash", 1, replay=d)
            for _ in range(7):
                step(b, "B", replay.score, seats)
            self.assertEqual(a, b)
            self.assertAlmostEqual(g.spent, 14 * 0.0034)
            with self.assertRaises(ValueError):
                replay.score(next(questions()), "4/B/1/p000")

    def test_errors(self):
        with tempfile.TemporaryDirectory() as d:

            def fail(body):
                raise TimeoutError

            obs = next(questions())
            g = Gateway(d, "flash", 0.00001, transport=fail)
            with self.assertRaises(RuntimeError):
                g.score(obs, "t")
            self.assertEqual(g.spent, 0)
            g.budget = 1
            self.assertEqual(g.score(obs, "t"), rule(obs))
            self.assertEqual(g.failures, 2)
            self.assertGreater(g.spent, 0)
            self.assertEqual(Gateway(d, "flash", 1, transport=reply).spent, g.spent)
            with self.assertRaises(ValueError):
                validate({"A": True, "B": 40}, obs["plans"])

    def test_empty_response(self):
        with tempfile.TemporaryDirectory() as d:

            def empty(body):
                result = reply(body)
                result["choices"][0]["message"]["content"] = " "
                return result

            g = Gateway(d, "flash", 1, transport=empty)
            g.score(next(questions()), "blank")
            self.assertEqual(g.report()["fallbacks"], 1)


class CliTest(unittest.TestCase):
    def test_full_pilot_and_replay(self):
        from contextlib import redirect_stdout
        from io import StringIO

        from lifelab.__main__ import main
        from lifelab.policy import read

        with tempfile.TemporaryDirectory() as folder, redirect_stdout(StringIO()):
            src = Path(folder) / "pilot"
            dest = Path(folder) / "offline"
            args = [
                "lifelab",
                "--provider",
                "flash",
                "--remote",
                "20",
                "--arms",
                "ABCD",
                "--limit",
                "600",
                "--budget",
                "4",
            ]
            with (
                patch.dict(os.environ, {"DEEPSEEK_API_KEY": "dummy"}),
                patch(
                    "lifelab.policy.request",
                    side_effect=lambda url, key, body: reply(body),
                ) as transport,
                patch("sys.argv", args + ["--out", str(src), "--allow-api"]),
            ):
                main()
                self.assertEqual(transport.call_count, 560)
                main()
                self.assertEqual(transport.call_count, 560)
            with (
                patch("sys.argv", args + ["--out", str(dest), "--replay", str(src)]),
                patch(
                    "lifelab.policy.request", side_effect=AssertionError("offline only")
                ),
            ):
                main()
            self.assertEqual(read(src / "summary.json"), read(dest / "summary.json"))
