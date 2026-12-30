# How a question becomes an answer

```mermaid
flowchart TD
 A[Question] --> B{Clear follow-up?}
 B -->|Yes| C[Reuse previous topic]
 B -->|No| D{Model enabled?}
 D -->|Yes| E[Ollama tool selection]
 E -->|Empty| F[Constrained JSON retry]
 D -->|No| G[Keyword rules]
 E -->|Valid| H[Allowed topics]
 F -->|Valid| H
 F -->|Empty or invalid| G
 C --> H
 G --> H
 H --> I[Linux or Windows probes]
 I --> J[Normalized readings]
 J --> K[Plain language or JSON]
```

Model errors also fall back to rules. If no topic matches, the CLI reports uncertainty.
A single selected topic becomes the next turn's context. Multiple topics clear it.
The application stores no full conversation history.

| Topic | Linux | Windows |
|---|---|---|
| Memory | /proc/meminfo and optional dmidecode | Physical memory and memory array CIM classes |
| CPU | lscpu and /proc/cpuinfo | Win32_Processor |
| GPU | lspci or PCI IDs in sysfs | Win32_VideoController |
| Storage | lsblk JSON or sysfs | Get-PhysicalDisk |
| Battery | sysfs power supplies | Win32_Battery |
| Space | Root filesystem | Windows system drive |

## Trust boundaries

The model selects tool names. It cannot provide shell scripts, paths or command arguments.
Windows uses fixed PowerShell queries. Linux uses predefined executable arguments.
Hardware readings stay in Python. Missing information remains unknown.
A firmware ceiling does not establish compatible module sizes or user-accessible slots.

## Validation

The automated suite includes a loopback HTTP stand-in and simulated Windows and Linux
dispatch. The separate check_model.py script uses real Ollama without keyword fallback.
Physical Linux laptop verification is still pending.
