import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import ollama_runtime as runtime


class StartupTests(unittest.TestCase):
    def check(self, probes, launches):
        with tempfile.TemporaryDirectory() as tmp, patch.object(Path, "home", return_value=Path(tmp)), patch.object(runtime, "ready", side_effect=probes), patch.object(runtime, "launch", return_value=None) as launch, patch.object(runtime.time, "sleep"):
            runtime.ensure_running()
            self.assertEqual(launch.call_count, launches)

    def test_running(self):
        self.check([True], 0)

    def test_parallel_start(self):
        self.check([False, True], 0)

    def test_cold_start(self):
        self.check([False, False, TimeoutError(), True], 1)

    def test_busy_server(self):
        self.check([TimeoutError(), TimeoutError(), True], 0)

    def test_empty_or_missing_model_does_not_relaunch(self):
        for catalog in (set(), {"other:latest"}):
            with patch.object(runtime, "models", return_value=catalog), patch.object(runtime, "launch") as launch:
                with self.assertRaisesRegex(ValueError, "Ollama"):
                    runtime.require_model("qwen3:8b")
                launch.assert_not_called()

    def test_startup_failure_stops_before_inference(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(Path, "home", return_value=Path(tmp)), patch.object(runtime, "probe", return_value=False), patch.object(runtime, "launch") as launch:
            launch.return_value.poll.return_value = 1
            with self.assertRaises(RuntimeError):
                runtime.require_model("qwen3:8b")
            launch.assert_called_once()

    def test_plugin_check_model_before_post(self):
        import importlib.util
        path = Path(__file__).resolve().parents[1] / "plugins/providers/ollama.py"
        spec = importlib.util.spec_from_file_location("local_provider", path)
        provider = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(provider)
        with patch.object(runtime, "require_model", side_effect=ValueError("missing")) as check, patch.object(runtime.http, "open") as http:
            with self.assertRaises(ValueError):
                provider.chat({"model": "qwen3:8b"})
            check.assert_called_once_with("qwen3:8b")
            http.assert_not_called()
