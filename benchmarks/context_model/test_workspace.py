from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import workspace


class WorkspaceTests(unittest.TestCase):
    def tearDown(self):
        workspace._WORKSPACE = None

    def test_workspace_option_selects_and_creates_external_location(self):
        with TemporaryDirectory() as temporary:
            selected = Path(temporary) / "selected"
            self.assertEqual(workspace.configure_workspace(selected), selected.resolve())
            self.assertTrue(selected.is_dir())
            self.assertEqual(workspace.workspace_root(), selected.resolve())

    def test_environment_and_documented_default_are_external(self):
        with TemporaryDirectory() as temporary:
            selected = Path(temporary) / "from-env"
            with patch.dict("os.environ", {"CONTEXT_EVAL_WORKSPACE": str(selected)}):
                self.assertEqual(workspace.workspace_root(), selected.resolve())
        with patch.dict("os.environ", {"CONTEXT_EVAL_WORKSPACE": ""}):
            with TemporaryDirectory() as home:
                with patch.object(Path, "home", return_value=Path(home)):
                    fallback = workspace.workspace_root()
                self.assertEqual(
                    fallback,
                    (Path(home) / ".cache" / "context-model-evaluation").resolve(),
                )
        self.assertNotIn("benchmarks", fallback.parts)

    def test_all_cli_entrypoints_accept_workspace(self):
        package = Path(__file__).resolve().parent
        for name in (
            "run.py",
            "score.py",
            "perf.py",
            "determinism.py",
            "gpu_memory.py",
            "batch_eval.py",
            "batch_padded.py",
            "prefix_eval.py",
            "robustness.py",
        ):
            with self.subTest(name=name):
                result = subprocess.run(
                    [sys.executable, str(package / name), "--help"],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("--workspace", result.stdout)


if __name__ == "__main__":
    unittest.main()
