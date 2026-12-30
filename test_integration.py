import json
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

import hardware as h

ROOT = Path(__file__).resolve().parent


def cli(*args, questions=""):
    return subprocess.run([sys.executable, str(ROOT/"hardware.py"), *args],
                          input=questions, capture_output=True, text=True, timeout=15)


class Integration(unittest.TestCase):
    def test_conversation(self):
        result = cli("--demo", "--trace", questions="RAM?\nCan I add more?\nGPU?\n/reset\nit?\n/quit\n")
        self.assertEqual(result.returncode, 0)
        self.assertIn("supported RAM limit", result.stdout)
        self.assertIn("Discrete graphics", result.stdout)
        self.assertIn("no tools", result.stderr)

    def test_json(self):
        result = json.loads(cli("--demo", "--json", "overview").stdout)
        self.assertTrue(result["demo"])
        self.assertEqual(set(result["results"]), set(h.TOPICS))

    def test_free(self):
        self.assertEqual(h.rules("How much is free?", "storage"), ["space"])
        self.assertEqual(h.rules("disk space", None), ["space"])

    def test_full(self):
        self.assertIn("Both slots are occupied", h.reply("memory", {"slots_GiB":[16, 16], "limit_GiB":32}, "add more?"))

    def test_unknown_interface(self):
        disk = dict(name="sda", model=None, bytes=None, transport="usb", rotational=False)
        self.assertIn("can't confirm", h.answer("storage", [disk]))

    def test_unknown_measurement(self):
        self.assertIn("don't know", h.reply("cpu", {}, "CPU temperature?"))

    @patch("hardware.shutil.which", return_value=None)
    def test_missing_binary(self, which):
        self.assertEqual(h.run("cpu"), "")

    @patch("hardware.shutil.which", return_value="/usr/bin/lsblk")
    @patch("hardware.subprocess.run", side_effect=subprocess.TimeoutExpired("lsblk", 5))
    def test_timeout(self, run, which):
        self.assertEqual(h.run("storage"), "")
        self.assertFalse(run.call_args.kwargs["shell"])

    def test_loopback(self):
        seen = {}

        class Endpoint(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                seen["path"] = self.path
                seen["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"message":{"content":"fake specs","tool_calls":[{"function":{"name":"memory","arguments":{}}}]}}')

        with HTTPServer(("127.0.0.1", 0), Endpoint) as server:
            server.timeout = 3
            worker = threading.Thread(target=server.handle_request)
            worker.start()
            with patch.object(h, "OLLAMA_PORT", server.server_port):
                self.assertEqual(h.model_calls("local", "Can I add more?", "memory"), ["memory"])
            worker.join()
        self.assertEqual(seen["path"], "/api/chat")
        self.assertEqual(len(seen["body"]["tools"]), len(h.TOPICS))
        self.assertNotIn("MemTotal", str(seen["body"]))
