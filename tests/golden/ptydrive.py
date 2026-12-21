#!/usr/bin/env python3
"""Drive one prompt through an interactive `hermes -p <profile> chat` under a pty.

Hermes asks a human before an agent writes AGENTS.md / SOUL.md / CLAUDE.md
(`security.protected_instruction_files`) and refuses when nobody can answer, so `-z` cannot run
an install. This answers that approval panel and nothing else: it approves ONLY when every
protected path in the pending tool-call batch is inside the sandbox household or an
aos-e2e / aos-archiver / aos-steward profile directory; anything else is denied and logged.
It never turns the gate off. It also presses Enter on the first-run telemetry panel.

usage: ptydrive.py <profile> <prompt-file> <log> [--idle N] [--max N]
env:   AOS_SANDBOX    sandbox household root (required), e.g. <kit>/tests/.sandbox
       AOS_PROFILES   comma-separated profile names whose dirs are approvable
                      (default: aos-e2e,aos-archiver,aos-steward)
       DRIVE_CWD      working directory for hermes (default: a fresh temp dir)
"""
import os, pty, sys, time, select, re, fcntl, termios, struct, signal, json, tempfile

SANDBOX = os.path.join(os.path.realpath(os.environ["AOS_SANDBOX"]), "")
HOME = os.path.expanduser("~")
OK_PREFIX = [SANDBOX] + [f"{HOME}/.hermes/profiles/{p}/" for p in os.environ.get("AOS_PROFILES", "aos-e2e,aos-archiver,aos-steward").split(",")]
ANSI = re.compile(r"\x1b\[[0-9;?<>=]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(\x07|\x1b\\)|\x1b[()][A-Z0-9]|\x1b[=>MD78]")
PATH_RE = re.compile(r"(~?/[A-Za-z0-9_./@+-]+)")

def norm(p):
    p = p.replace("~", HOME, 1) if p.startswith("~") else p
    return os.path.normpath(p)

def allowed(path):
    n = norm(path)
    if os.path.basename(n).lower() not in ("agents.md", "claude.md", "soul.md", ".cursorrules"):
        return False
    return any(n.startswith(pfx) for pfx in OK_PREFIX) and ".." not in path

PROT = ("agents.md", "claude.md", "soul.md", ".cursorrules")
def pending_paths(profile):
    """Protected-basename paths in the newest assistant tool-call batch, from the profile's state.db
    (the batch is persisted before its tools run). Returns (paths, all_args_text)."""
    import sqlite3
    db = f"{HOME}/.hermes/profiles/{profile}/state.db"
    for _ in range(6):
        try:
            c = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=3)
            row = c.execute("select id, tool_calls from messages where role='assistant' and tool_calls is not null order by id desc limit 1").fetchone()
            c.close()
        except Exception:
            row = None
        if row:
            try:
                calls = json.loads(row[1])
            except Exception:
                calls = []
            paths = []
            for tc in calls:
                fn = tc.get("function", {})
                if fn.get("name") not in ("write_file", "patch"):
                    continue
                try:
                    a = json.loads(fn.get("arguments") or "{}")
                except Exception:
                    a = {}
                cand = []
                for k in ("path", "file_path", "filepath"):
                    if isinstance(a.get(k), str):
                        cand.append(a[k])
                for k in ("patch", "diff", "content"):
                    if isinstance(a.get(k), str):
                        cand += re.findall(r"\*\*\* (?:Update|Add|Delete) File:\s*(\S+)", a[k])
                        cand += re.findall(r"^(?:\+\+\+|---) [ab]?/?(\S+)", a[k], re.M)
                paths += [x for x in cand if os.path.basename(x).lower() in PROT]
            if paths:
                return paths, row[0]
        time.sleep(0.5)
    return [], None

def main():
    profile, pfile, log = sys.argv[1:4]
    idle = int(sys.argv[sys.argv.index("--idle")+1]) if "--idle" in sys.argv else 90
    mx = int(sys.argv[sys.argv.index("--max")+1]) if "--max" in sys.argv else 1800
    prompt = open(pfile).read().strip()
    pid, fd = pty.fork()
    if pid == 0:
        os.chdir(os.environ.get("DRIVE_CWD") or tempfile.mkdtemp(prefix="aos-drive-"))
        os.environ["TERM"] = "xterm-256color"
        os.execvp("hermes", ["hermes", "-p", profile, "chat"])
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 50, 160, 0, 0))
    lf = open(log, "ab", buffering=0)
    events = []
    buf = ""          # stripped text since last decision
    full = ""
    t0 = last = time.time()
    sent = False
    answered = 0
    seen_working = False
    panel_seen = None
    tele = False
    state = None; state_at = t0; sent_at = t0
    def send(s):
        os.write(fd, s.encode())
    while True:
        r, _, _ = select.select([fd], [], [], 1.0)
        now = time.time()
        if r:
            try:
                d = os.read(fd, 65536)
            except OSError:
                break
            if not d:
                break
            lf.write(d); last = now
            txt = ANSI.sub("", d.decode("utf-8", "replace")).replace("\r", "\n")
            buf += txt; full += txt
            if not sent and now - t0 > 12 and ("❯" in full or ">" in full):
                pass
        if not sent and not tele and "No thanks" in full[-3000:] and now - last > 2:
            send("\r"); tele = True; events.append(("telemetry_no_thanks", "default selected"))
        if not sent and now - last > 4 and now - t0 > 8 and "aos-e2e ❯" in full[-3000:]:
            send(prompt); time.sleep(0.5); send("\r"); sent = True; sent_at = now; buf = ""
            events.append(("prompt_sent", prompt[:80]))
        # approval panel?  (spinner keeps redrawing, so never wait for quiet)
        if sent and "1. Allow once" in buf[-6000:] and "Dangerous Command" in buf[-6000:]:
            if panel_seen is None:
                panel_seen = now
            elif now - panel_seen > 1.0:
                tail = buf[-6000:]
                m = re.search(r"Write to protected agent-instruction file\(s\): (.*?)\.\s+These", tail)
                targets = m.group(1) if m else "?"
                paths, mid = pending_paths(profile)
                path = ", ".join(paths) if paths else None
                ok = bool(paths) and all(allowed(x) for x in paths) and \
                     all(targets.strip().lower() != "?" for _ in [0]) and \
                     sorted({os.path.basename(x).lower() for x in paths}) == sorted({t.strip().lower() for t in targets.split(",")})
                events.append(("approval_panel", {"targets": targets, "path": path, "answer": "once" if ok else "deny"}))
                events[-1] = (events[-1][0], dict(events[-1][1], t=int(now-t0)))
                dm = re.findall(r"(\d)\.\s*Deny", tail)
                if ok:
                    send("1")
                elif dm:
                    send(dm[-1])
                else:
                    send("\x1b")   # ESC cancels
                events[-1][1]["panel_text"] = " ".join(tail[-700:].split())[:300]
                buf = ""; panel_seen = None
        else:
            panel_seen = None
        if now - t0 > mx:
            events.append(("max_time", mx)); break
        if r:
            sm = re.findall(r"state=(\w+)", d.decode("utf-8", "replace"))
            if sm:
                state = sm[-1]; state_at = now
        if sent and state in ("done", "idle") and now - state_at > 20 and now - sent_at > 20:
            events.append(("turn_done", state)); break
        if sent and now - last > idle:
            events.append(("idle_end", idle)); break
    try:
        send("\x03"); time.sleep(1); send("/exit\r"); time.sleep(2)
        os.kill(pid, signal.SIGTERM)
    except Exception:
        pass
    open(log + ".events.json", "w").write(json.dumps(events, indent=1))
    open(log + ".txt", "w").write(full)
    print(json.dumps(events, indent=1))

main()
