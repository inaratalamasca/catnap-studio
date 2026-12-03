"""Linux audio, network and browser observations for the Artemis collector."""

from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from ipaddress import ip_address
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from threading import Event, Lock, Thread
import time

VERSION = "1.0.0"
# v1.0.0: capture a rolling baseline and the PipeWire/audio state around each mark.
PING = re.compile(r"time[=<]([\d.]+)\s*ms")
AUDIO_EVENT = re.compile(r"xrun|underrun|overrun|broken pipe|pipewire|audio|alsa|webrtc|wireplumber|discord|brave|amdgpu", re.I)
WARNING = re.compile(r"xrun|underrun|overrun|fail|error|reset|timeout|broken pipe", re.I)
CREDENTIALS = re.compile(
    r'(?i)([?&](?:access_token|refresh_token|id_token|token|api_key|code|signature)=)[^&#\s"\']+'
    r'|((?:authorization|proxy-authorization|cookie|set-cookie)\s*:\s*)[^\r\n]+'
)
APPS = {"brave", "brave-browser", "Discord", "discord", "GoofCord", "goofcord", "obs", "pipewire",
        "pipewire-pulse", "wireplumber", "firefox", "chrome"}


def utc(when=None):
    stamp = datetime.now(timezone.utc) if when is None else datetime.fromtimestamp(when, timezone.utc)
    return stamp.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def command(args, timeout=3, limit=160000):
    try:
        with tempfile.TemporaryFile() as output:
            result = subprocess.run(args, stdout=output, stderr=subprocess.STDOUT, timeout=timeout, check=False,
                                    env={**os.environ, "LC_ALL": "C"})
            output.seek(0)
            data = output.read(limit + 1)
        return {"status": result.returncode, "truncated": len(data) > limit,
                "text": data[:limit].decode("utf-8", errors="replace")}
    except (OSError, subprocess.TimeoutExpired) as error:
        return {"status": None, "error": type(error).__name__, "text": ""}


def tail(path, limit=128000):
    try:
        with path.open("rb") as f:
            f.seek(max(0, path.stat().st_size - limit))
            return f.read(limit).decode("utf-8", errors="replace")
    except OSError:
        return ""


def route():
    result = command(["ip", "-j", "route", "get", "1.1.1.1"])
    try:
        return json.loads(result["text"])[0]
    except (ValueError, IndexError, TypeError):
        return {}


def ping(address):
    if not address:
        return None
    try:
        ip_address(address)
    except ValueError:
        return None
    reply = command(["ping", "-n", "-c", "1", "-W", "1", address], timeout=2)
    match = PING.search(reply["text"])
    return {"ms": float(match[1]) if match else None, "status": reply["status"]}


def pipewire_counts(text):
    total = 0
    nodes = 0
    for line in text.splitlines():
        fields = line.split(maxsplit=9)
        if fields[:2] == ["S", "ID"]:
            nodes, total = 0, 0
        elif len(fields) >= 9 and fields[1].isdigit() and fields[8].isdigit():
            nodes += 1
            total += int(fields[8])
    return (nodes, total) if nodes else (None, None)


def cpu_ticks():
    try:
        with Path("/proc/stat").open() as f:
            ticks = [int(field) for field in f.readline().split()[1:9]]
        return sum(ticks), ticks[3] + ticks[4]
    except (OSError, ValueError, IndexError):
        return None


def memory_pct():
    text = tail(Path("/proc/meminfo"))
    total = re.search(r"^MemTotal:\s*(\d+)", text, re.M)
    free = re.search(r"^MemAvailable:\s*(\d+)", text, re.M)
    return round(100 * (1 - int(free[1]) / int(total[1])), 1) if total and free else None


def process_snapshot():
    result = []
    for path in Path("/proc").iterdir():
        if not path.name.isdigit():
            continue
        try:
            name = (path / "comm").read_text().strip()
            if name not in APPS:
                continue
            stat = (path / "stat").read_text().split(") ", 1)[1].split()
            info = {"id": int(path.name), "app": name, "state": stat[0], "cpuTicks": int(stat[11])+int(stat[12]),
                    "rssBytes": int(stat[21]) * os.sysconf("SC_PAGE_SIZE")}
            if name in ("brave", "brave-browser"):
                flags = (path / "cmdline").read_bytes().split(b"\0")
                info["braveProcess"] = next((flag[7:].decode(errors="replace") for flag in flags if flag.startswith(b"--type=")), "browser")
                info["debugLogging"] = any(flag.startswith(b"--enable-logging") for flag in flags)
            result.append(info)
        except (OSError, ValueError, IndexError):
            continue
    return result


class Monitor:
    def __init__(self):
        self.history = deque(maxlen=25)
        self.lock = Lock()
        self.stopped = Event()
        self.worker = Thread(target=self.run, daemon=True)
        self.worker.start()

    def run(self):
        previous = None
        while not self.stopped.is_set():
            moment = time.monotonic()
            location = route()
            counters = cpu_ticks()
            cpu = None
            if counters and previous and counters[0] > previous[0]:
                cpu = round(100 * (1 - (counters[1] - previous[1]) / (counters[0] - previous[0])), 1)
            previous = counters
            sample = {
                "time": utc(), "cpuPct": cpu, "memoryPct": memory_pct(),
                "router": ping(location.get("gateway")), "cloud": ping("1.1.1.1"),
                "pipewire": command(["pw-top", "-b", "-n", "2"], timeout=3, limit=32000),
            }
            with self.lock:
                self.history.append(sample)
            self.stopped.wait(max(0, 5 - (time.monotonic() - moment)))

    def samples(self):
        with self.lock:
            return list(self.history)


def diagnostic_log(body):
    return CREDENTIALS.sub(lambda match: (match[1] or match[2]) + "[redacted]", body)


def browser_logs(state_dir, marked):
    config = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    brave = [
        state_dir / "brave-debug.log",
        config / "BraveSoftware/Brave-Browser/chrome_debug.log",
        Path.home() / ".var/app/com.brave.Browser/config/BraveSoftware/Brave-Browser/chrome_debug.log"
    ]
    result = {}
    for path in brave:
        body = tail(path, 180000)
        if body:
            result[str(path)] = {"modified": utc(path.stat().st_mtime), "tail": diagnostic_log(body)}
    for app in ("obs-studio", "discord", "discordcanary", "GoofCord"):
        try:
            files = sorted((config / app / "logs").glob("*.log"), key=lambda path: path.stat().st_mtime)[-2:]
            for path in files:
                if path.stat().st_mtime >= marked - 1800:
                    result[str(path)] = {"modified": utc(path.stat().st_mtime), "tail": diagnostic_log(tail(path))}
        except OSError:
            continue
    return result


def snapshot():
    checks = {
        "pipewireGraph": (["pw-dump", "-N"], 2000000),
        "pipewireLiveStats": (["pw-top", "-b", "-n", "2"], 90000),
        "wireplumber": (["wpctl", "status"], 100000),
        "pulseAudioGraph": (["pactl", "-f", "json", "list"], 600000),
        "pulseAudioDefaults": (["pactl", "info"], 16000),
        "audioLinks": (["pw-link", "-iolI"], 100000),
        "interfaceCounters": (["ip", "-s", "-j", "link"], 100000),
        "wireless": (["iw", "dev"], 30000),
        "audioServiceStates": (["systemctl", "--user", "show", "pipewire", "pipewire-pulse", "wireplumber",
                                "--property=ActiveState,SubState,Result,NRestarts"], 20000),
    }
    with ThreadPoolExecutor(max_workers=6) as workers:
        futures = {name: workers.submit(command, args, 5, limit) for name, (args, limit) in checks.items()}
        live_route = route()
        device = live_route.get("dev")
        if device and re.fullmatch(r"[a-zA-Z0-9_.:-]{1,32}", device):
            futures["wirelessLink"] = workers.submit(command, ["iw", "dev", device, "link"])
        alsa = {"cards": tail(Path("/proc/asound/cards")), "devices": tail(Path("/proc/asound/pcm"))}
        for dev in sorted(Path("/proc/asound").glob("card*/pcm*/sub*"))[:100]:
            alsa[str(dev)] = {name: tail(dev / name, 5000) for name in ("hw_params", "sw_params", "status")}
        return {"time": utc(), "state": {name: future.result() for name, future in futures.items()},
                "alsa": alsa, "route": live_route, "applications": process_snapshot()}


def logs(state_dir, marked):
    interval = ["--since", f"@{int(marked) - 120}", "--until", f"@{int(time.time())}"]
    common = ["journalctl", "--no-pager", "--quiet", "-n", "500", "-o", "short-iso-precise", *interval]
    audio = command([*common, "--user", "-u", "pipewire", "-u", "pipewire-pulse", "-u", "wireplumber",
                     "-u", "xdg-desktop-portal", "-u", "xdg-desktop-portal-kde"], 5)
    brave = command([*common, "--user", "_COMM=brave", "+", "_COMM=brave-browser"], 5)
    kernel = command([*common, "-k"], 5)
    brave["text"] = diagnostic_log(brave["text"])
    kernel["text"] = "\n".join(line for line in kernel["text"].splitlines() if AUDIO_EVENT.search(line))
    try:
        saved = browser_logs(state_dir, marked)
    except OSError:
        saved = {}
    return {"audio": audio, "braveJournal": brave, "kernelSignals": kernel, "applicationFiles": saved}


def brief(sample, current, messages):
    pipewire = current.get("state", {}).get("pipewireLiveStats", {}).get("text", "")
    nodes, errors = pipewire_counts(pipewire or sample.get("pipewire", {}).get("text", ""))
    warnings = sum(bool(WARNING.search(line)) for key in ("audio", "kernelSignals", "braveJournal")
                   for line in messages.get(key, {}).get("text", "").splitlines())
    cloud = sample.get("cloud") or {}
    router = sample.get("router") or {}
    return {"audioNodes": nodes, "pipewireErrors": errors, "logWarnings": warnings, "cpuPct": sample.get("cpuPct"),
            "memoryPct": sample.get("memoryPct"), "cloudPingMs": cloud.get("ms"), "routerPingMs": router.get("ms")}
