import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import desktop


class LauncherTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "model folder"
        self.output = self.root.parent / "my outputs"

    def test_missing_install(self):
        with self.assertRaisesRegex(ValueError, "sdpa_varlen"):
            desktop.prepare(self.root, self.output, 8100)
        self.assertFalse(self.output.exists())

    def test_environment(self):
        for name in desktop.REQUIRED:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        with patch.dict(os.environ, HF_HUB_CACHE="existing"):
            command, env = desktop.prepare(self.root, self.output, 8100)
        self.assertTrue(self.output.is_dir())
        self.assertEqual(command[0], str(self.root / desktop.PYTHON))
        self.assertTrue(Path(command[-1]).is_file())
        self.assertEqual(env["TRELLIS_PORT"], "8100")
        self.assertEqual(env["HF_HUB_CACHE"], "existing")
        self.assertEqual(env["TRELLIS_ROOT"], str(self.root))
        self.assertEqual(env["SPARSE_ATTN_BACKEND"], "sdpa")

    def test_monitor(self):
        events = desktop.Queue()
        process = subprocess.Popen(
            [sys.executable, "-c", "print('loading');print('TRELLIS_STUDIO_READY');exit(3)"],
            stdout=subprocess.PIPE, text=True)
        desktop.monitor(process, events)
        self.assertEqual(events.get_nowait(), "loading\n")
        self.assertEqual(events.get_nowait(), "TRELLIS_STUDIO_READY\n")
        self.assertEqual(events.get_nowait(), 3)
