# Interview and demo guide

## Thirty-second introduction

I built a local Python assistant that answers questions about laptop hardware.
A local language model selects read-only inspection tools. Python normalizes
the readings and writes the answer. When someone asks whether they can upgrade
their RAM, the assistant distinguishes occupied slots from verified compatibility.

## Live demo

From the project folder on Windows, run the following command with Ollama running.

    python hardware.py --model qwen3:1.7b --trace

On Linux substitute python3 for python. Ask each question after the prompt.

1. How much RAM do I have? Explain installed memory versus OS-usable memory.
2. Can I upgrade it? Point out that context selects only memory.
3. What about my GPU? Explain the switch to a different tool.
4. Is my SSD NVMe? Distinguish the interface from drive capacity.
5. Enter /quit to exit.

For an offline rehearsal, use python hardware.py --demo --trace.
These readings are fictional and the default router uses rules.

## Questions to prepare for

**What if the model fails?** Empty tool calls trigger one structured selection retry.
If selection still fails, rules can handle familiar questions. Trace shows the route.

**Why avoid free-form model answers?** Templates keep numeric claims tied to observed
values. This limits flexibility but makes results easier to verify.

**What bug did you encounter?** An upgrade follow-up selected five probes.
The router now resolves short follow-ups from the last unambiguous topic.
A regression test checks both operating system paths.

**What remains uncertain?** Firmware may overstate upgrade capacity. The app
cannot confirm per-slot limits. Linux hardware varies, so I would next compare
readings on a physical Linux laptop with the manufacturer's specifications.
