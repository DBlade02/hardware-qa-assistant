import unittest
from unittest.mock import patch
import hardware as h

class Retry(unittest.TestCase):
    def simulate(self, topic):
        with patch("hardware.http.client.HTTPConnection") as client:
            response = client.return_value.getresponse.return_value
            response.status = 200
            response.read.side_effect = ['{"message":{}}', h.json.dumps({"message":{"content":h.json.dumps({"topics":[topic]})}})]
            return h.model_calls("test","disk?",None)

    def test_json(self):
        self.assertEqual(self.simulate("storage"),["storage"])

    def test_invalid(self):
        with self.assertRaises(ValueError):
            self.simulate("shell")

    def test_live_followup(self):
        from contextlib import ExitStack, redirect_stdout, redirect_stderr
        from io import StringIO
        from unittest.mock import call
        import windows_reader

        for platform in ("linux", "win32"):
            with self.subTest(platform=platform), ExitStack() as stack:
                enter = stack.enter_context
                linux = enter(patch.object(h, "inspect", return_value=None))
                windows = enter(patch.object(windows_reader, "inspect_windows", return_value=None))
                enter(patch("sys.platform", platform))
                enter(patch("sys.argv", ["hardware.py", "--model", "test"]))
                questions = ["RAM?", "Can I upgrade it?", "GPU?", "/quit"]
                enter(patch("builtins.input", side_effect=questions))
                model = enter(patch.object(h, "model_calls", side_effect=[["memory"], ["gpu"]]))
                enter(redirect_stdout(StringIO()))
                enter(redirect_stderr(StringIO()))
                h.main()
                active, other = (windows, linux) if platform == "win32" else (linux, windows)
                self.assertEqual(model.call_count, 2)
                self.assertEqual(active.call_args_list, [call("memory"), call("memory"), call("gpu")])
                other.assert_not_called()

    def test_firmware(self):
        for q in ["RAM?", "Can I upgrade it?"]:
            msg = h.reply("memory", {"slots_GiB":[4,4],"limit_GiB":128}, q)
            self.assertNotIn("120 GiB", msg)
            self.assertIn("8 GiB", msg)
