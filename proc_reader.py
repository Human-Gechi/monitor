import os
import time

PROC = "/proc"

# Linux process
PROCESS_STATES = {
    "R": "Running",
    "S": "Sleeping (interruptible)",
    "D": "Uninterruptible sleep (usually I/O)",
    "T": "Stopped",
    "t": "Tracing stop",
    "Z": "Zombie",
    "X": "Dead",
    "I": "Idle",
}


class ProcessNotFound(Exception):
    """Raised when a PID does not exist or already exited"""


def _read_file(path):
    with open(path, "r") as f:
        return f.read()


def clock_ticks_per_second():
    """SC_CLK_TCK -- how many 'ticks' /proc/[pid]/stat's time fields are in."""
    return os.sysconf("SC_CLK_TCK")


def system_uptime_seconds():
    """Parses /proc/uptime, whose first field is seconds since boot."""
    raw = _read_file(f"{PROC}/uptime")
    uptime_seconds = float(raw.split()[0])
    return uptime_seconds


def list_pids():
    """Every numeric entry in /proc is a running process's PID."""
    return sorted(
        int(entry) for entry in os.listdir(PROC) if entry.isdigit()
    )


def get_cmdline(pid):
    """
    /proc/[pid]/cmdline stores argv separated by null bytes instead of
    spaces. Kernel threads have an empty cmdline (they show up as e.g.
    [kworker/0:1] in /proc/[pid]/status's Name field instead).
    """
    try:
        raw = _read_file(f"{PROC}/{pid}/cmdline")
    except FileNotFoundError:
        raise ProcessNotFound(pid)
    return raw.replace("\0", " ").strip()


def get_status(pid):
    """
    Parses the key-value pairs in /proc/[pid]/status. Returns the fields
    most relevant to understanding process state and memory footprint:

      Name  - executable name (truncated to 15 chars by the kernel)
      State- single-letter code, expanded via PROCESS_STATES
      PPid - parent PID
      Threads- number of threads in the thread group
      VmSize- virtual memory size (everything mapped, incl. unused)
      VmRSS- resident set size (physical memory actually in use)
    """
    try:
        raw = _read_file(f"{PROC}/{pid}/status")
    except FileNotFoundError:
        raise ProcessNotFound(pid)

    fields = {}
    for line in raw.splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        fields[key.strip()] = value.strip()

    state_code = fields.get("State", "?").split()[0]

    return {
        "pid": pid,
        "name": fields.get("Name", "?"),
        "state_code": state_code,
        "state": PROCESS_STATES.get(state_code, f"Unknown ({state_code})"),
        "ppid": int(fields.get("PPid", -1)),
        "threads": int(fields.get("Threads", 0)),
        "vm_size_kb": _parse_kb(fields.get("VmSize")),
        "vm_rss_kb": _parse_kb(fields.get("VmRSS")),
    }


def _parse_kb(value):
    if not value:
        return 0
    return int(value.split()[0])


def get_uptime(pid):
    """
    Computes how long a process has been running by combining:
      field 22 of /proc/[pid]/stat: starttime, in clock ticks since boot
      /proc/uptime: current system uptime in seconds
      SC_CLK_TCK: ticks-per-second, to convert starttime into seconds

    field 22 is offset carefully because field 2 (comm, the process name)
    is wrapped in parentheses and may itself contain spaces, which would
    otherwise throw off a naive split(' ')[n] approach.
    """
    try:
        raw = _read_file(f"{PROC}/{pid}/stat")
    except FileNotFoundError:
        raise ProcessNotFound(pid)

    after_comm = raw[raw.rfind(")") + 1:].split()

    starttime_ticks = int(after_comm[19])

    ticks_per_sec = clock_ticks_per_second()
    process_start_seconds = starttime_ticks / ticks_per_sec
    uptime_seconds = system_uptime_seconds() - process_start_seconds
    return max(uptime_seconds, 0)


def get_process_info(pid):
    """Convenience wrapper combining status + cmdline + uptime for one PID."""
    info = get_status(pid)
    info["cmdline"] = get_cmdline(pid) or f"[{info['name']}]"
    info["uptime_seconds"] = round(get_uptime(pid), 1)
    return info


def get_meminfo():
    """
    Parses /proc/meminfo directly and derives the same headline numbers
    the `free` command shows, computed by hand rather than delegated to it:

      total - MemTotal
      free- MemFree
      available - MemAvailable (kernel's estimate of usable memory)
      cached- Cached + SReclaimable (approximates `free`'s "buff/cache")
      used- total - free - cached (a common definition of "used")
    """
    raw = _read_file(f"{PROC}/meminfo")
    fields = {}
    for line in raw.splitlines():
        key, value = line.split(":", 1)
        # values look like "123456 kB"
        fields[key.strip()] = int(value.strip().split()[0])

    total = fields.get("MemTotal", 0)
    free = fields.get("MemFree", 0)
    available = fields.get("MemAvailable", free)
    cached = fields.get("Cached", 0) + fields.get("SReclaimable", 0)
    used = max(total - free - cached, 0)

    return {
        "total_kb": total,
        "free_kb": free,
        "available_kb": available,
        "cached_kb": cached,
        "used_kb": used,
        "used_percent": round((used / total) * 100, 1) if total else 0.0,
    }
