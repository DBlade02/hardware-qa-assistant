"""Optional live acceptance check. Never falls back to keyword matching."""
import argparse
import http.client
import sys
from hardware import model_calls

parser = argparse.ArgumentParser()
parser.add_argument("model", help="Local model tag")
args = parser.parse_args()
cases = [
    ("How much RAM do I have?", None, "memory"),
    ("Can I add more?", "memory", "memory"),
    ("Is my SSD NVMe?", None, "storage"),
    ("And what about my GPU?", "storage", "gpu"),
]
failed = 0
for question, previous, expected in cases:
    try:
        calls = model_calls(args.model, question, previous)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, http.client.HTTPException) as exc:
        sys.exit(f"FAIL {question} {type(exc).__name__}: {exc}")
    ok = calls == [expected]
    print("PASS" if ok else "FAIL", question, calls)
    failed += int(not ok)
sys.exit(int(bool(failed)))
