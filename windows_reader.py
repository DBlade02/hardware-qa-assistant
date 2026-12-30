"""Only fixed queries are passed to Windows PowerShell."""
import ctypes
import json
import shutil
import subprocess
from pathlib import Path

QUERIES = {
    "cpu": "Get-CimInstance Win32_Processor | Select-Object Name,NumberOfCores,NumberOfLogicalProcessors",
    "gpu": "Get-CimInstance Win32_VideoController | Select-Object Name",
    "storage": """Get-PhysicalDisk | Select-Object FriendlyName,Size,DeviceId,
        @{n='Bus';e={[string]$_.BusType}},@{n='Media';e={[string]$_.MediaType}}""",
    "battery": "Get-CimInstance Win32_Battery | Select-Object Name,EstimatedChargeRemaining,BatteryStatus",
    "memory": """[pscustomobject]@{
        modules=@(Get-CimInstance Win32_PhysicalMemory | Select-Object Capacity)
        arrays=@(Get-CimInstance Win32_PhysicalMemoryArray | Where-Object {$_.Use -eq 3} | Select-Object MemoryDevices,MaxCapacity)
    }"""
}


def query(topic, system):
    script = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
              "$ErrorActionPreference='Stop'; $items=@(" + QUERIES[topic] +
              "); ConvertTo-Json -InputObject $items -Depth 5 -Compress")
    exe = system / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    result = subprocess.run([str(exe), "-NoProfile", "-NonInteractive", "-Command", script],
                            cwd=system, stdin=subprocess.DEVNULL, shell=False,
                            capture_output=True, timeout=18, check=True)
    return json.loads(result.stdout.decode("utf-8-sig"))


def normalize(topic, rows):
    if not rows:
        return None
    if topic == "cpu":
        return dict(model=", ".join(r["Name"].strip() for r in rows),
                    cores=sum(r["NumberOfCores"] for r in rows),
                    threads=sum(r["NumberOfLogicalProcessors"] for r in rows))
    if topic == "gpu":
        return [r["Name"] for r in rows if r.get("Name")]
    if topic == "storage":
        return [dict(name="Disk "+str(r["DeviceId"]), model=r["FriendlyName"],
                     bytes=r["Size"], transport=r["Bus"],
                     rotational={"SSD": False, "HDD": True}.get(r["Media"])) for r in rows]
    if topic == "battery":
        states = {1:"discharging", 2:"AC power", 3:"fully charged", 6:"charging"}
        return [dict(name=r["Name"] or "Battery", charge=str(r["EstimatedChargeRemaining"])
                     if r["EstimatedChargeRemaining"] in range(101) else "",
                     status=states.get(r["BatteryStatus"], "unknown status")) for r in rows]
    if topic == "memory":
        sizes = [int(m["Capacity"])/2**30 for m in rows[0]["modules"]]
        if not sizes or min(sizes) <= 0:
            return None
        info = {"installed_GiB": sum(sizes)}
        arrays = rows[0]["arrays"]
        if len(arrays) == 1:
            count = arrays[0]["MemoryDevices"] or 0
            if len(sizes) <= count <= 128:
                info["slots_GiB"] = sizes + [0]*(count-len(sizes))
                maximum = arrays[0]["MaxCapacity"] or 0
                if maximum < 2**31 and maximum/2**20 >= sum(sizes):
                    info["limit_GiB"] = maximum/2**20
        return info


def inspect_windows(topic):
    buf = ctypes.create_unicode_buffer(32768)
    if not ctypes.windll.kernel32.GetSystemDirectoryW(buf, len(buf)):
        return None
    system = Path(buf.value)
    if topic == "space":
        usage = shutil.disk_usage(system.anchor)
        return dict(volume=system.drive, free=usage.free, total=usage.total)
    try:
        return normalize(topic, query(topic, system))
    except (subprocess.SubprocessError, KeyError, TypeError, AttributeError, ValueError, OSError):
        return None
