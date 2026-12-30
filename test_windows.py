import unittest
from windows_reader import normalize
from hardware import reply


class WindowsTests(unittest.TestCase):
    def test_memory(self):
        data = normalize("memory", [{"modules":[{"Capacity":8*2**30}],
                      "arrays":[{"MemoryDevices":2, "MaxCapacity":32*2**20}]}])
        self.assertIn("supported RAM limit", reply("memory", data, "can I add more?"))

    def test_missing_array(self):
        data = normalize("memory", [{"modules":[{"Capacity":8*2**30}], "arrays":[]}])
        self.assertNotIn("slots_GiB", data)

    def test_drive(self):
        data = normalize("storage", [dict(DeviceId=0, FriendlyName="Sample", Size=512000000000,
                                          Bus="NVMe", Media="SSD")])
        self.assertIn("NVMe confirmed", reply("storage", data, "SSD?"))

    def test_cpu(self):
        self.assertEqual(normalize("cpu", [dict(Name="CPU", NumberOfCores=6,
                         NumberOfLogicalProcessors=12)])["threads"], 12)

    def test_gpu(self):
        self.assertEqual(normalize("gpu", [{"Name":"Intel"},{"Name":"NVIDIA"}]), ["Intel","NVIDIA"])

    def test_battery(self):
        data = normalize("battery", [dict(Name="BAT", EstimatedChargeRemaining=0, BatteryStatus=1)])
        self.assertEqual(data[0]["charge"], "0")
