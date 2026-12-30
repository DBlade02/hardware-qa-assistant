import unittest
from unittest.mock import patch
import hardware as h

DMI = """Handle 0x0010, DMI type 16
Physical Memory Array
    Use: System Memory
    Maximum Capacity: 64 GB
    Number Of Devices: 2
Handle 0x0011, DMI type 17
Memory Device
    Array Handle: 0x0010
    Size: 16384 MB
Handle 0x0012, DMI type 17
Memory Device
    Array Handle: 0x0010
    Size: No Module Installed
"""


class Tests(unittest.TestCase):
    def test_upgrade(self):
        data = h.parse_memory(DMI, "MemTotal: 15728640 kB")
        self.assertEqual(data["slots_GiB"], [16, 0])
        msg = h.answer("memory", data)
        self.assertIn("supported upgrade limit is unverified", msg)
        self.assertNotIn("32 GiB", msg)

    def test_incomplete(self):
        for text in ("", DMI.replace("No Module Installed", "Unknown"), DMI.split("Handle 0x0012")[0]):
            self.assertNotIn("slots_GiB", h.parse_memory(text, ""))

    def test_denied(self):
        self.assertEqual(h.parse_memory("", "MemTotal: 1048576 kB"), {"MemTotal": 1})

    def test_context(self):
        self.assertEqual(h.rules("Can I add more?", "memory"), ["memory"])
        self.assertEqual(h.rules("and what about the GPU?", "memory"), ["gpu"])

    @patch("hardware.run", return_value='{"blockdevices":[{"type":"disk","name":"nvme0n1","size":512000000000,"rota":false}]}')
    def test_disk(self, run):
        self.assertIn("512.0 GB, NVME", h.answer("storage", h.storage()))

    @patch("hardware.http.client.HTTPConnection")
    def test_model(self, client):
        response = client.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"message":{"tool_calls":[{"function":{"name":"shell"}},{"function":{"name":"cpu","arguments":{"cmd":"x"}}},{"function":{"name":"gpu","arguments":{}}}]}}'
        self.assertEqual(h.model_calls("test", "graphics?", None), ["gpu"])

    def test_closed_commands(self):
        with self.assertRaises(KeyError):
            h.run("echo hello")

    @patch("hardware.run", return_value="")
    @patch("hardware.read", return_value="model name\t: Test CPU")
    def test_cpu(self, read, run):
        self.assertEqual(h.inspect("cpu")["model"], "Test CPU")
