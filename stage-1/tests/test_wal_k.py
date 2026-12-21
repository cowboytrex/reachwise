"""K-WAL (contract stage-1 D14(b), §15): a complete corrupt WAL line refuses startup
and leaves the file bytes unchanged; a torn final line alone is ignored on load.
The valid reset line is produced by the engine's own writer (_rewrite), not hand-rolled."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app import engine  # noqa: E402
from app.state import State  # noqa: E402


def _valid_reset_bytes(d):
    e = engine.Engine(d)          # fresh dir: no WAL yet
    reset = {"teams": [], "feed_token": "f", "scanner_token": "s", "ops_token": "o", "deployments": []}
    e._rewrite(State(reset))      # engine's own writer emits the reset record
    with open(os.path.join(d, "wal.jsonl"), "rb") as f:
        return f.read()


class KWal(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.wal = os.path.join(self.dir, "wal.jsonl")
        self.reset = _valid_reset_bytes(self.dir)

    def test_corrupt_complete_middle_line_refuses_and_keeps_bytes(self):
        data = self.reset + b"{not json\n" + self.reset
        with open(self.wal, "wb") as f:
            f.write(data)
        with self.assertRaises(RuntimeError) as cm:
            engine.Engine(self.dir)
        self.assertIn("line 2", str(cm.exception))
        with open(self.wal, "rb") as f:
            self.assertEqual(f.read(), data)

    def test_torn_final_line_alone_is_ignored(self):
        with open(self.wal, "wb") as f:
            f.write(self.reset + b'{"t":"x"')
        engine.Engine(self.dir)  # must start
        with open(self.wal, "rb") as f:
            self.assertEqual(f.read(), self.reset)


if __name__ == "__main__":
    unittest.main()
