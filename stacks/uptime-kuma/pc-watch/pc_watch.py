#!/usr/bin/env python3
"""Watches a Windows PC over SSH and reports to Uptime Kuma (README: PC watcher).

One SSH connection stays open and runs probe.ps1 on the PC, which sends a line
every 15 seconds and another when Windows starts shutting down. So a PC that
was shut down on purpose can be told apart from one that just disappeared, and
only the second is an alert. When the PC is back after starting without a
proper shutdown, that is sent to ntfy as a message of its own.
"""
import base64
import json
import os
import re
import socket
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

HOST = os.environ["PC_WATCH_HOST"]
T3_PORT = os.environ.get("PC_WATCH_T3_PORT", "")
ROUTER = os.environ["ROUTER_HOST"]
KUMA = os.environ.get("KUMA_URL", "http://localhost:10009")
NTFY = os.environ.get("NTFY_URL", "http://localhost:10008")
STATE = Path(os.environ["STATE_DIRECTORY"]) / "state.json"

TICK = 20  # seconds between reports to Uptime Kuma
SILENT = 60  # no line from the PC for this long: it's gone
LEAVING = 180  # going away this soon after "leaving" was on purpose
T3_GRACE = 180  # T3 Code may be away this long (updates, restarts)
BOOT_GRACE = 300  # and this long after the PC appears
NETWORK_GRACE = 120  # after the router was away, give the PC time to reconnect

lock = threading.Lock()
state = {"last_beat": 0, "leaving": 0, "last_cut": None}
try:
    state.update(json.loads(STATE.read_text()))
except (OSError, ValueError):
    pass
online_since = 0.0
t3_seen = 0.0


def save():
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state))
    tmp.replace(STATE)


def clock(t):
    same_day = time.localtime(t)[:3] == time.localtime()[:3]
    return time.strftime("%H:%M" if same_day else "%a %d %b %H:%M", time.localtime(t))


def notify(title, message):
    body = json.dumps({"topic": "alerts", "title": title, "message": message, "priority": 4, "tags": ["zap"]})
    login = base64.b64encode(f"homelab:{os.environ['NTFY_PUBLISHER_PASSWORD']}".encode()).decode()
    req = urllib.request.Request(NTFY, body.encode(), {"Authorization": f"Basic {login}"})
    urllib.request.urlopen(req, timeout=10).close()


def report_cut(record, code, held, last_beat):
    """The PC's newest start without a proper shutdown; tell once about each."""
    if state["last_cut"] == record:
        return
    if state["last_cut"] is not None:  # None: first run, only remember it
        if code not in ("", "0"):
            why = f"Windows crashed (blue screen, code {int(code):#x})."
        elif held == "1":
            why = "It was switched off by holding the power button."
        else:
            why = "It lost power, froze or was reset. Windows recorded no crash."
        when = f" Last seen {clock(last_beat)}." if last_beat else ""
        notify("PC went off without shutting down", f"{why}{when} Back on {clock(time.time())}.")
    with lock:
        state["last_cut"] = record
        save()


def handle(line):
    global online_since, t3_seen
    now = time.time()
    if m := re.fullmatch(r"cut (\d+) (\d*) ([01])", line):
        try:
            report_cut(*m.groups(), state["last_beat"])
        except OSError as e:  # not remembered, so it's sent on the next connect
            print(f"could not send to ntfy: {e}", flush=True)
    elif m := re.fullmatch(r"beat ([01-])", line):
        with lock:
            if now - state["last_beat"] > SILENT or not online_since:
                online_since = now
                print("PC is on", flush=True)
            state["last_beat"] = now
            if now - state["leaving"] > LEAVING:
                state["leaving"] = 0  # only signed out, or a cancelled shutdown
            if m[1] != "0":
                t3_seen = now
            save()
    elif line == "leaving":
        print("PC is shutting down, going to sleep or signing out", flush=True)
        with lock:
            state["leaving"] = now
            save()


def listen():
    probe = (Path(__file__).parent / "probe.ps1").read_text()
    # One statement block without comments: shorter than the 8191-character
    # command limit of Windows once it's encoded.
    probe = "\n".join(l.strip() for l in probe.splitlines() if l.strip() and not l.lstrip().startswith("#"))
    probe = probe.replace("__T3_PORT__", str(int(T3_PORT or 0)))
    command = "powershell -NoProfile -NonInteractive -EncodedCommand " + base64.b64encode(probe.encode("utf-16-le")).decode()
    ssh = ["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-o", "ServerAliveInterval=10",
           "-o", "ServerAliveCountMax=3", "-o", "LogLevel=ERROR", HOST, command]
    while True:
        with subprocess.Popen(ssh, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors="replace") as p:
            for line in p.stdout:
                handle(line.strip())
        time.sleep(10)


def router_up():
    try:
        socket.create_connection((ROUTER, 53), timeout=3).close()
        return True
    except OSError:
        return False


def push(token, up, msg):
    query = urllib.parse.urlencode({"status": "up" if up else "down", "msg": msg})
    try:
        urllib.request.urlopen(f"{KUMA}/api/push/{token}?{query}", timeout=10).close()
    except OSError as e:
        print(f"could not report to Uptime Kuma: {e}", flush=True)


def main():
    threading.Thread(target=listen, daemon=True).start()
    started, previous = time.time(), ((True, "Checking"), (True, "Checking"))
    router_away = 0.0
    time.sleep(TICK)
    while True:
        if not router_up():
            router_away = time.time()
        now = time.time()
        with lock:
            last, leaving = state["last_beat"], state["leaving"]
        t3 = (True, "Not checked")
        if now - last < SILENT:
            pc = (True, f"On since {clock(online_since)}" if online_since else "On")
            t3 = (True, "Running")
            if now - t3_seen > T3_GRACE and now - online_since > BOOT_GRACE:
                t3 = (False, f"Not running since {clock(t3_seen)}" if t3_seen else "Not running")
        elif leaving and last - leaving < LEAVING:
            pc = (True, f"Off or asleep since {clock(last)} (normal shutdown)")
            t3 = (True, "PC is off")
        elif now - router_away < NETWORK_GRACE or now - started < SILENT:
            pc = t3 = None  # can't tell; see below
        else:
            pc = (False, f"Stopped responding at {clock(last)} without shutting down" if last else "Can't be reached")
            t3 = (True, "PC can't be reached")
        pc = pc or previous[0]
        t3 = t3 or previous[1]
        previous = (pc, t3)
        push(os.environ["PC_PUSH_TOKEN"], *pc)
        if T3_PORT:
            push(os.environ["T3_PUSH_TOKEN"], *t3)
        time.sleep(TICK)


if __name__ == "__main__":
    main()
