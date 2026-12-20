import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

SPEC = importlib.util.spec_from_file_location("prepare_run", Path(__file__).resolve().parents[1] / "scripts/prepare_run.py")
tool = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tool)


class PreparationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.workspace = self.root / "workspace with spaces"
        self.config = self.root / "seats.json"
        self.settings = {s: {"harness": "Codex", "model": "example-model", "effort": "high"} for s in tool.SEATS}
        self.write_config()
        for name in tool.REQUIRED_INPUTS:
            path = self.workspace / "starfield-buildathon-2026" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("fixture: not a real challenge checkout")

    def write_config(self):
        self.config.write_text(json.dumps(self.settings))

    def test_prepares_configured_inputs_without_fabricating_outputs(self):
        result = tool.prepare(self.workspace, self.config)
        self.assertEqual(subprocess.check_output(["git", "-C", str(result), "branch", "--show-current"], text=True).strip(), "main")
        self.assertEqual(list((result / "stage-1").iterdir()), [])
        self.assertFalse((result / "stage-2").exists())
        self.assertFalse((result / "room.json").exists())
        self.assertFalse((result / "usage.json").exists())
        for seat in tool.SEATS:
            mandate = (result / "mandates" / f"{seat.lower()}.md").read_text()
            self.assertTrue(mandate.startswith("Harness: Codex\nModel: example-model\nEffort: high\n"))
            self.assertNotIn("UNCONFIGURED", mandate)
        self.assertIn(str(result), (result.parent / "dispatch.txt").read_text())
        self.assertEqual((result / "FACTORY.md").read_text(), (Path(tool.__file__).parents[1] / "FACTORY.md").read_text())
        readme = (result / "README.md").read_text()
        self.assertIn("| Builder | Codex | example-model |", readme)
        self.assertIn("exposure", readme)

    def test_existing_run_is_never_overwritten(self):
        result = tool.prepare(self.workspace, self.config)
        sentinel = result / "keep.txt"
        sentinel.write_text("original")
        with self.assertRaisesRegex(ValueError, "Refusing existing"):
            tool.prepare(self.workspace, self.config)
        self.assertEqual(sentinel.read_text(), "original")

    def test_metadata_order_does_not_depend_on_config_order(self):
        self.settings = {s: {"provider": "Hosted", "model": "example-model", "harness": "Codex"} for s in tool.SEATS}
        self.write_config()
        result = tool.prepare(self.workspace, self.config)
        self.assertTrue((result / "mandates/coordinator.md").read_text().startswith(
            "Harness: Codex\nModel: example-model\nProvider: Hosted\n"
        ))

    def test_placeholder_model_rejected_before_any_output(self):
        self.settings["Builder"]["model"] = "UNCONFIGURED"
        self.write_config()
        with self.assertRaisesRegex(ValueError, "placeholders"):
            tool.prepare(self.workspace, self.config)
        self.assertFalse((self.workspace / "band-work").exists())

    def test_missing_official_spec_rejected(self):
        (self.workspace / "starfield-buildathon-2026" / tool.REQUIRED_INPUTS[-1]).unlink()
        with self.assertRaisesRegex(ValueError, "Missing official"):
            tool.prepare(self.workspace, self.config)
        self.assertFalse((self.workspace / "band-work").exists())

    def test_metadata_injection_and_missing_seat_rejected(self):
        self.settings["Reviewer"]["model"] = "example\nextra instructions"
        self.write_config()
        with self.assertRaisesRegex(ValueError, "single-line"):
            tool.load_config(self.config)
        del self.settings["Reviewer"]
        self.write_config()
        with self.assertRaisesRegex(ValueError, "exactly"):
            tool.load_config(self.config)


if __name__ == "__main__":
    unittest.main()
