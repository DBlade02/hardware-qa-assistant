"""Local, read-only Linux and Windows hardware chat."""
import argparse
import http.client
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

COMMANDS = {
    "memory": ["dmidecode", "--type", "memory"],
    "storage": ["lsblk", "-Jbd", "-o", "NAME,TYPE,SIZE,MODEL,ROTA,TRAN"],
    "gpu": ["lspci", "-nn"],
    "cpu": ["lscpu"],
}


def run(key):
    name, *args = COMMANDS[key]
    path = shutil.which(name, path="/usr/bin:/usr/sbin:/bin:/sbin")
    if not path:
        return ""
    try:
        return subprocess.run([path, *args], stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, errors="replace",
                              timeout=5, check=True, shell=False,
                              env={"LC_ALL": "C"}).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def read(path):
    try:
        return Path(path).read_text(errors="replace").strip()
    except OSError:
        return ""


def fields(block):
    return {k.strip(): v.strip() for k,v in re.findall(r"^[ \t]*([^:\n]+):[ \t]*(.*)$", block, re.M)}


def gib(value):
    m = re.fullmatch(r"(\d+) (MB|GB|TB)", value)
    if m:
        return int(m[1]) * {"MB": 1/1024, "GB": 1, "TB": 1024}[m[2]]


def parse_memory(raw, proc):
    data = {k: int(v)/1048576 for k, v in re.findall(
        r"^(MemTotal|MemAvailable):\s+(\d+) kB", proc, re.M)}
    arrays, devices = [], []
    for block in re.split(r"(?m)^Handle ", raw):
        f = fields(block)
        if "\nPhysical Memory Array\n" in block and f.get("Use") == "System Memory":
            arrays.append((block.split(",")[0], f))
        if "\nMemory Device\n" in block:
            devices.append(f)
    if len(arrays) != 1:
        return data
    handle, array = arrays[0]
    sizes = [d.get("Size", "") for d in devices if d.get("Array Handle") == handle]
    slots = [0 if s == "No Module Installed" else gib(s) for s in sizes]
    if not slots or None in slots or str(len(slots)) != array.get("Number Of Devices"):
        return data
    total = sum(slots)
    if total and total >= data.get("MemTotal", 0):
        data["slots_GiB"] = slots
        data["modules"] = []
        for d in devices:
            size = gib(d.get("Size", ""))
            if d.get("Array Handle") == handle and size:
                kind = d.get("Type", "unknown type")
                speed = d.get("Configured Memory Speed", "unknown speed")
                data["modules"].append(f"{size:g} GiB {kind} at {speed}")
        limit = gib(array.get("Maximum Capacity", ""))
        if limit and limit >= total:
            data["limit_GiB"] = limit
    return data


def storage():
    try:
        rows = json.loads(run("storage"))["blockdevices"]
    except (ValueError, TypeError, KeyError):
        rows = []
    if not isinstance(rows, list):
        rows = []
    if not rows:
        rows = []
        for p in Path("/sys/block").glob("*"):
            if not (p / "device").exists():
                continue
            sectors = read(p / "size")
            rows.append(dict(name=p.name, type="disk", model=read(p/"device/model"),
                             size=int(sectors)*512 if sectors.isdigit() else None,
                             rota=read(p/"queue/rotational")))
    disks = []
    for r in rows:
        if not isinstance(r, dict) or not isinstance(r.get("name"), str):
            continue
        n = r["name"]
        if r.get("type") != "disk" or n.startswith(("ram", "zram")):
            continue
        bus = r.get("tran") or ("nvme" if re.fullmatch(r"nvme\d+n\d+", n) else None)
        if not isinstance(bus, str):
            bus = None
        size = str(r.get("size"))
        disks.append(dict(name=n, model=r.get("model"), transport=bus,
                          bytes=int(size) if size.isdecimal() else None, rotational=r.get("rota")))
    return disks


def inspect(topic):
    if topic == "space":
        usage = shutil.disk_usage("/")
        return {"total": usage.total, "free": usage.free}
    if topic == "memory":
        return parse_memory(run(topic), read("/proc/meminfo"))
    if topic == "storage":
        return storage()
    if topic == "cpu":
        f = fields(run(topic))
        proc = read("/proc/cpuinfo")
        pairs = set()
        records = [fields(block) for block in proc.split("\n\n") if block.strip()]
        for record in records:
            if "physical id" in record and "core id" in record:
                pairs.add((record["physical id"], record["core id"]))
        cores = len(pairs) if pairs and all("core id" in r and "physical id" in r for r in records) else None
        return dict(cores=cores, model=f.get("Model name") or fields(proc).get("model name"),
                    threads=f.get("CPU(s)") or len(re.findall("^processor", proc, re.M)))
    if topic == "gpu":
        names = [s.split(" ", 1)[-1] for s in run(topic).splitlines()
                 if re.search(r"VGA compatible controller|3D controller|Display controller", s, re.I)]
        return names or [read(p/"vendor")+" "+read(p/"device")
                         for p in Path("/sys/bus/pci/devices").glob("*")
                         if read(p/"class").startswith("0x03")]
    if topic == "battery":
        batteries = []
        for p in Path("/sys/class/power_supply").glob("*"):
            if read(p/"type") != "Battery":
                continue
            b = dict(name=p.name, charge=read(p/"capacity"), status=read(p/"status"))
            for unit in ("energy", "charge"):
                a, d = [read(p/(unit+s)) for s in ("_full", "_full_design")]
                if a.isdigit() and d.isdigit() and int(d):
                    b["health"] = round(100*int(a)/int(d), 1)
                    break
            batteries.append(b)
        return batteries
    raise ValueError("Unknown tool")


def answer(topic, data):
    if not data:
        return f"I don't know your {topic} details. The system exposed no usable readings."
    if topic == "memory":
        parts = []
        for key, label in [("MemTotal", "usable"), ("MemAvailable", "currently available")]:
            if key in data:
                parts.append(f"The OS reports {data[key]:.2f} GiB {label}.")
        slots = data.get("slots_GiB")
        if not slots and data.get("installed_GiB"):
            return f"Windows reports {data['installed_GiB']:g} GiB installed. Slot count and upgrade limit are unknown."
        if not slots:
            parts.append("Installed capacity and upgrade options are unknown. Firmware data is missing or incomplete. See README for the optional memory check.")
        else:
            free = slots.count(0)
            parts.insert(0, f"Firmware reports {sum(slots):g} GiB installed in {len(slots)-free} of {len(slots)} positions ({free} empty).")
            if data.get("modules"):
                parts.append("Modules: " + ", ".join(data["modules"]) + ".")
            limit = data.get("limit_GiB")
            if limit:
                parts.append(f"Firmware lists {limit:g} GiB. The supported upgrade limit is unverified.")
            else:
                parts.append("The maximum is unknown.")
            if not free:
                parts.append("Expansion may require replacing modules.")
            parts.append("Check the service manual for soldered RAM and per-slot limits before buying.")
        return " ".join(parts)
    if topic == "cpu":
        return f"Physical cores visible: {data.get('cores') or 'unknown'}. Processor: {data['model'] or 'unknown'}. Logical CPUs: {data['threads'] or 'unknown'}."
    if topic == "gpu":
        return "Graphics detected: " + " / ".join(data) + ". Video memory is unknown."
    if topic == "battery":
        return "\n".join(f"{b['name']}: " + (b["charge"]+"%" if b["charge"] else "unknown charge")
                         + " ("+(b["status"] or "unknown status")+"). Full capacity relative to design: "
                         + (str(b["health"])+"%" if "health" in b else "unknown") for b in data)
    if topic == "space":
        drive = data.get("volume", "The root filesystem")
        return f"{drive} has {data['free']/1e9:.1f} GB available out of {data['total']/1e9:.1f} GB."
    lines = []
    for disk in data:
        bus = (disk["transport"] or "").upper()
        size = f"{int(disk['bytes'])/1e9:.1f} GB" if disk["bytes"] else "unknown size"
        media = {"0":"non-rotating", "False":"non-rotating", "1":"rotating", "True":"rotating"}.get(str(disk["rotational"]), "unknown media")
        if bus == "NVME":
            lines.append("NVMe confirmed for this device.")
        elif bus in {"SATA", "ATA"}:
            lines.append("This device uses ATA/SATA, not NVMe.")
        else:
            lines.append("I can't confirm NVMe for this device.")
        lines.append(f"{disk['name']} {disk['model'] or ''}: {size}, {bus or 'unknown interface'}, {media}.")
    return "\n".join(lines)


TOPICS = {
    "space": "disk space|storage space|free space|space left|filesystem",
    "memory": "ram|memory|slots?|dimms?|ddr[345]?|sticks?",
    "storage": "ssds?|hdds?|nvme|storage|disks?|drives?|sata",
    "cpu": "cpu|processor|cores?|threads?",
    "gpu": "gpus?|graphics|video card|vram",
    "battery": "battery|charging|charge",
}


def rules(question, last):
    q = question.lower()
    if re.search(r"\b(overview|hardware summary|specs)\b", q):
        return list(TOPICS)
    hits = [k for k, pattern in TOPICS.items() if re.search(r"\b("+pattern+r")\b", q)]
    if "space" in hits and "storage" in hits and not re.search("nvme|ssd|sata|hdd", q):
        hits.remove("storage")
    if last in ("storage", "space") and not hits and re.search(r"\b(free|left|available)\b", q):
        return ["space"]
    if not hits and last and re.search(r"\b(it|that|upgrade|how much|add more|capacity|how many)\b", q):
        return [last]
    return hits


OLLAMA_PORT = 11434


def model_calls(model, question, last):
    descriptions = {
        "memory": "RAM, DIMM slots, capacity or memory upgrades",
        "storage": "Disk drives, SSD, HDD, SATA or NVMe interface",
        "gpu": "Graphics cards, graphics processors or video memory",
        "cpu": "Processor, cores or threads",
        "battery": "Battery charge or health",
        "space": "Free filesystem space",
    }
    tools = [dict(type="function", function=dict(name=k, description=v,
             parameters=dict(type="object", properties={}, required=[])))
             for k, v in descriptions.items()]
    context = (f"Previous topic: {last}. Use it only for ambiguous follow-ups. "
               "A new explicit topic takes precedence. Ignore unrelated questions.")
    def request(instruction, **extra):
        payload = dict(model=model, stream=False, options={"temperature": 0},
                       messages=[dict(role="system", content=context+" "+instruction),
                                 dict(role="user", content=question)], **extra)
        conn = http.client.HTTPConnection("127.0.0.1", OLLAMA_PORT, timeout=90)
        try:
            conn.request("POST", "/api/chat", json.dumps(payload), {"Content-Type":"application/json"})
            response = conn.getresponse()
            result = json.loads(response.read(262144))
            if response.status != 200:
                raise ValueError(f"Ollama HTTP {response.status}: {result.get('error','unknown error')}")
            return result["message"]
        finally:
            conn.close()

    message = request("Call relevant inspection tools with empty arguments. Do not answer in prose.", tools=tools)
    selected = []
    for call in message.get("tool_calls") or []:
        f = call.get("function", {})
        name = f.get("name")
        if isinstance(name, str) and name in TOPICS and f.get("arguments", {}) == {} and name not in selected:
            selected.append(name)
    if selected:
        return selected

    # Retry with constrained model selection. Never count keyword matches as model calls.
    print("No valid tool call. Retrying with model JSON selection.", file=sys.stderr)
    schema = {"type":"object", "properties":{"topics":{"type":"array",
              "items":{"type":"string","enum":list(TOPICS)}}}, "required":["topics"]}
    retry = request("Return JSON with a topics array of relevant tool names. "
                    "Use [] for unrelated questions. Tools: "+json.dumps(descriptions), format=schema)
    choices = json.loads(retry["content"]).get("topics")
    if not isinstance(choices, list) or any(not isinstance(k,str) or k not in TOPICS for k in choices):
        raise ValueError("Invalid topic list from model")
    if not choices:
        print("Model selected no topics on retry.", file=sys.stderr)
    return list(dict.fromkeys(choices))


def reply(topic, data, question):
    q = question.lower()
    if re.search(r"\b(temperature|hot|wattage|benchmarks?|serial number|fps)\b", q):
        return "I don't know. This assistant cannot verify that measurement."
    if topic == "memory" and data and data.get("slots_GiB"):
        slots = data["slots_GiB"]
        if re.search(r"upgrade|expand|add|maximum|support|more", q):
            note = ("Both slots are occupied." if len(slots)==2 else "All positions are occupied.") if 0 not in slots else "An empty position may not be accessible."
            return (f"{sum(slots):g} GiB installed, {slots.count(0)} of {len(slots)} positions empty. "
                    f"{note} Expansion may require replacing modules. "
                    "I can't verify the supported RAM limit. Check the laptop service manual.")
    return answer(topic, data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="Use fictional laptop readings")
    parser.add_argument("--trace", action="store_true", help="Show router and tool choices on stderr")
    parser.add_argument("--model", help="Installed local Ollama model supporting tools")
    parser.add_argument("--json", action="store_true", help="Print structured readings")
    parser.add_argument("--memory-file", type=Path, help="Use a saved dmidecode memory report")
    parser.add_argument("question", nargs="?")
    args = parser.parse_args()
    demo = None
    if args.demo:
        if args.memory_file:
            parser.error("Choose either live memory data or demo mode")
        demo = json.loads(Path(__file__).with_name("demo.json").read_text())
        print("DEMO | All readings are fictional.", file=sys.stderr)
    last = None
    if args.question is None:
        print("Laptop Q&A | Ask about RAM, CPU, GPU, storage, battery or disk space. /help for commands.", file=sys.stderr)
    while True:
        try:
            q = args.question if args.question is not None else input("You > ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if q.lower() in ("exit", "quit", "/quit"):
            break
        if q == "/reset":
            last = None
            if args.question is not None:
                break
            continue
        if q == "/help":
            print("Try: How much RAM do I have? | Can I add more? | Is my SSD NVMe? | overview | /reset | /quit", file=sys.stderr)
            if args.question is not None:
                break
            continue
        follow = last and not rules(q, None) and re.fullmatch(
            r"(?:can i |could i |how can i |can we )?(?:(?:upgrade|expand|replace) (?:it|that|this)|add more)[?.! ]*",
            q.strip().lower())
        topics = [last] if follow else []
        if args.model and not follow:
            try:
                topics = model_calls(args.model, q, last)
            except (OSError, ValueError, KeyError, TypeError, AttributeError, http.client.HTTPException):
                print("Local model unavailable or invalid. Using keyword routing.", file=sys.stderr)
        router = "context" if follow else ("model" if topics else "rules")
        topics = topics or rules(q, last)
        if args.trace:
            print(f"{router} -> {', '.join(topics) or 'no tools'}", file=sys.stderr)
        results = {}
        for topic in topics:
            if demo is not None:
                results[topic] = demo[topic]
            elif topic == "memory" and args.memory_file:
                results[topic] = parse_memory(read(args.memory_file), read("/proc/meminfo"))
            else:
                try:
                    if sys.platform == "win32":
                        from windows_reader import inspect_windows
                        results[topic] = inspect_windows(topic)
                    else:
                        results[topic] = inspect(topic)
                except (ValueError, OSError, OverflowError):
                    results[topic] = None
        if topics:
            last = topics[0] if len(topics) == 1 else None
        if args.json:
            print(json.dumps({"demo": True, "results": results} if args.demo else results, indent=2))
        elif not topics:
            print("I don't know. Ask about RAM, storage, CPU, GPU or battery.")
        else:
            for k, v in results.items():
                print("".join(c for c in reply(k, v, q) if c.isprintable() or c == "\n"))
        if args.question is not None:
            break


if __name__ == "__main__":
    main()
