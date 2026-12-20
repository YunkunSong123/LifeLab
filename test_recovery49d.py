"""Guard throughput improvements and mandatory 429 holds without live inference."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_transport49c import KEY, PROMPT, Clock
from town import admit21, launch21, launch27, launch28, meter21, server, watch27
from town.v49c import limits, transport
from town.v49c.limits import QWEN, Pace
from town.v49d import pace
from town.v49d.pace import QwenPace


class Recovery(unittest.TestCase):
    def test_success_spacing_capped_after_token_adjustment_and_increases_speed(self):
        controller = QwenPace.for_model(QWEN)
        controller.interval = 36
        spacings = []
        for tokens in (7200, 3500, 3500, 3500):
            start = controller.ready
            controller.dispatched(start)
            call = {"input": tokens - 10, "output": 10}
            controller.received(QWEN, call, start + 1, 1)
            spacings.append(controller.ready - start)
            self.assertEqual(call["pace49c"]["successSpacing"], spacings[-1])
        self.assertEqual(spacings, [65, 47.25, 47.25, 35.4375])
        for _ in range(100):
            controller.succeeded()
        self.assertEqual(controller.interval, 1)

    def test_only_qwen_changes_and_old_deadlines_survive_migration(self):
        self.assertIs(type(QwenPace.for_model(launch27.GLM)), Pace)
        self.assertIs(type(QwenPace.for_model("other")), Pace)
        old = {"interval": 120, "successes": 1, "failures": 0, "recovering": True, "nextAt": 1210}
        recent = (1000, 2, server.pack({"input": 3490, "output": 10, "pace49c": old}))
        controller = QwenPace.for_model(QWEN)
        controller.restore(recent, wall=1100, now=500)
        self.assertEqual(controller.ready, 610)
        controller.dispatched(610)
        controller.received(QWEN, {"input": 3490, "output": 10}, 611, 1)
        self.assertEqual(controller.ready, 657.25)

    def test_provider_waits_are_never_shortened_and_survive_restart(self):
        clock = Clock()
        self.enterContext(patch.object(transport, "time", clock))
        self.enterContext(patch.object(limits, "time", clock))
        self.enterContext(patch.object(pace, "time", clock))
        self.enterContext(patch.object(watch27, "log"))
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        journal = meter21.Journal(folder / "study.sqlite", {})
        self.addCleanup(journal.db.close)
        plan = admit21.plan21()
        starts = []

        def send(route, body):
            starts.append(clock.now)
            if len(starts) <= 4:
                limits.DETAILS.get().update(dimension="TPM", retryAfter=98)
                if len(starts) == 2:
                    (folder / "PAUSE").touch()
                return {"error": "HTTP 429", "halt": False}
            call = launch21.simulated(route, body)
            return dict(call, input=3680)

        with patch.object(transport, "Pace", QwenPace), transport.protocol():
            meter = launch28.ReliableMeter(journal, plan, 10, send)
            with (
                patch.object(meter.changed, "wait", clock.advance),
                self.assertRaisesRegex(ValueError, "暂停"),
            ):
                meter(KEY, QWEN, PROMPT)
            (folder / "PAUSE").unlink()
            restored = launch28.ReliableMeter(journal, plan, 10, send)
            with patch.object(restored.changed, "wait", clock.advance):
                self.assertEqual(restored(KEY, QWEN, PROMPT), "{}")
                self.assertEqual(restored(KEY + "0", QWEN, PROMPT), "{}")
        self.assertEqual(starts[:5], [10000, 10098, 10228, 10488, 10788])
        self.assertLessEqual(starts[5] - starts[4], 65)
        self.assertGreater(starts[5] - starts[4], 0)
        self.assertEqual(journal.db.execute("SELECT COUNT(*) FROM calls").fetchone()[0], 6)
