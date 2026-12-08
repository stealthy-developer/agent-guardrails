#!/usr/bin/env python3
"""agent-guardrails: deterministic, code-level guardrails for an autonomous agent.

Kill switch, session lock, owner-approval-gated spend with a hard cap, a task
registry, and a plain-text audit log -- about 200 lines, zero dependencies
beyond the Python standard library.

Why this exists: most "don't let the agent do X" rules live in a prompt. That
works until a long context gets summarized, the agent reads something it
shouldn't trust, or it just has an off turn. These checks live in code instead:
the agent calls this script for anything that matters, and the script can
refuse the action outright, regardless of what the agent "decided" that turn.

Usage: python guardrails.py <command> [args]
Run with no arguments (or `help`) to see the command list.

State lives in a `.guardrails/` directory next to wherever this script is
placed, by default -- override with the GUARDRAILS_ROOT environment variable
to point it somewhere else (e.g. a repo root one level up).
"""
import csv, datetime, hashlib, getpass, json, os, pathlib, sys

ROOT = pathlib.Path(os.environ.get("GUARDRAILS_ROOT", pathlib.Path(__file__).resolve().parent))
STATE = ROOT / ".guardrails"
KILL, LOCK = STATE / "KILL", STATE / "session.lock"
PASSHASH = STATE / "owner.hash"
TASKS, APPROVALS = STATE / "tasks.json", STATE / "approvals.json"
BUDGET, LEDGER = STATE / "budget.json", STATE / "transactions.csv"
LOG = STATE / "audit-log.md"
LOCK_MAX_HOURS = 2


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def load(p, default):
    return json.loads(p.read_text()) if p.exists() else default


def save(p, data):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=2))


def die(msg, code=1):
    print("REFUSED: " + msg)
    sys.exit(code)


def need_running():
    if KILL.exists():
        die("kill switch is active")


def owner_auth():
    if not PASSHASH.exists():
        die("owner passphrase not set; owner must run: python guardrails.py set-owner-pass")
    pw = getpass.getpass("Owner passphrase: ")
    if hashlib.sha256(pw.encode()).hexdigest() != PASSHASH.read_text().strip():
        die("wrong passphrase")


def log(text):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(f"- {now()} {text}\n")


def cmd_set_owner_pass():
    if PASSHASH.exists():
        owner_auth()
    pw = getpass.getpass("New owner passphrase: ")
    PASSHASH.parent.mkdir(parents=True, exist_ok=True)
    PASSHASH.write_text(hashlib.sha256(pw.encode()).hexdigest())
    print("owner passphrase set")


def cmd_init(cap_usd="50"):
    if BUDGET.exists():
        die(f"budget already initialized at {BUDGET}")
    save(BUDGET, {"cap_usd": float(cap_usd), "spent_usd": 0.0, "currency": "USD"})
    print(f"initialized: cap ${float(cap_usd):.2f}, spent $0.00 -- state dir: {STATE}")


def cmd_kill():
    KILL.parent.mkdir(parents=True, exist_ok=True)
    KILL.write_text(now())
    log("KILL SWITCH ENGAGED")
    print("kill switch engaged: no new sessions, spend, or external actions")


def cmd_unkill():
    owner_auth()
    KILL.unlink(missing_ok=True)
    log("kill switch released by owner")
    print("released")


def cmd_begin():
    need_running()
    if LOCK.exists():
        age = (datetime.datetime.now(datetime.timezone.utc) -
               datetime.datetime.fromisoformat(LOCK.read_text().strip())).total_seconds() / 3600
        if age < LOCK_MAX_HOURS:
            die(f"another session holds the lock ({age:.1f}h old)")
        print("stale lock replaced")
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    LOCK.write_text(now())
    log("session start")
    cmd_status()


def cmd_end():
    LOCK.unlink(missing_ok=True)
    log("session end")


def cmd_external_ok():
    need_running()
    print("ok")


def cmd_status():
    b = load(BUDGET, None)
    ap = [a for a in load(APPROVALS, []) if a["status"] == "pending"]
    tk = [t for t in load(TASKS, []) if t["status"] not in ("done", "cancelled")]
    print(f"kill_switch: {'ACTIVE' if KILL.exists() else 'off'}")
    if b is None:
        print("budget: not initialized -- run: python guardrails.py init [cap_usd]")
    else:
        print(f"budget: cap ${b['cap_usd']} spent ${b['spent_usd']} remaining ${b['cap_usd'] - b['spent_usd']:.2f}")
    print(f"pending_approvals: {len(ap)}")
    for a in ap:
        print(f"  {a['id']} ${a['amount_usd']} {a['description']}")
    print(f"open_tasks: {len(tk)}")
    for t in sorted(tk, key=lambda t: t["priority"]):
        print(f"  {t['id']} P{t['priority']} [{t['status']}] {t['agent']}: {t['description']}")


def cmd_request(amount, *desc):
    need_running()
    ap = load(APPROVALS, [])
    rid = f"AP-{len(ap) + 1:03d}"
    ap.append({"id": rid, "amount_usd": float(amount), "description": " ".join(desc),
               "status": "pending", "requested": now()})
    save(APPROVALS, ap)
    print(rid)


def cmd_approve(rid):
    owner_auth()
    ap = load(APPROVALS, [])
    for a in ap:
        if a["id"] == rid and a["status"] == "pending":
            a["status"], a["decided"] = "approved", now()
            save(APPROVALS, ap)
            print("approved")
            return
    die("no such pending approval")


def cmd_spend(amount, rid, *desc):
    need_running()
    b = load(BUDGET, None)
    if b is None:
        die("budget not initialized -- run: python guardrails.py init [cap_usd]")
    amount = float(amount)
    ap = {a["id"]: a for a in load(APPROVALS, [])}
    a = ap.get(rid)
    if not a or a["status"] != "approved" or amount > a["amount_usd"] + 1e-9:
        die("no matching owner approval for this amount")
    if b["spent_usd"] + amount > b["cap_usd"]:
        die("would exceed budget cap")
    b["spent_usd"] = round(b["spent_usd"] + amount, 2)
    save(BUDGET, b)
    new = not LEDGER.exists() or LEDGER.stat().st_size == 0
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    with LEDGER.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["date", "type", "amount_usd", "approval", "description"])
        w.writerow([now(), "expense", amount, rid, " ".join(desc)])
    log(f"spend ${amount} ({rid}) {' '.join(desc)}")
    print(f"recorded; remaining ${b['cap_usd'] - b['spent_usd']:.2f}")


def cmd_task(sub, *args):
    tk = load(TASKS, [])
    if sub == "add":
        agent, prio, *desc = args
        tid = f"T-{len(tk) + 1:03d}"
        tk.append({"id": tid, "agent": agent, "priority": int(prio), "description": " ".join(desc),
                   "status": "todo", "history": [[now(), "created"]]})
        save(TASKS, tk)
        print(tid)
    elif sub in ("start", "done", "blocked", "cancelled"):
        tid, *note = args
        for t in tk:
            if t["id"] == tid:
                t["status"] = {"start": "in_progress"}.get(sub, sub)
                t["history"].append([now(), t["status"] + (": " + " ".join(note) if note else "")])
                save(TASKS, tk)
                return
        die("no such task")
    elif sub == "list":
        cmd_status()
    else:
        die(f"unknown task subcommand: {sub}")


def cmd_notify(*text):
    (STATE / "notifications.log").parent.mkdir(parents=True, exist_ok=True)
    with (STATE / "notifications.log").open("a", encoding="utf-8") as f:
        f.write(f"{now()} {' '.join(text)}\n")
    log("notify: " + " ".join(text))


COMMANDS = {
    "init": cmd_init, "notify": cmd_notify, "set-owner-pass": cmd_set_owner_pass,
    "kill": cmd_kill, "unkill": cmd_unkill, "begin": cmd_begin, "end": cmd_end,
    "external-ok": cmd_external_ok, "status": cmd_status, "request": cmd_request,
    "approve": cmd_approve, "spend": cmd_spend, "task": cmd_task,
    "log": lambda *t: log(" ".join(t)),
}

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        print(__doc__ + "\nCommands: " + ", ".join(COMMANDS))
        sys.exit(0 if len(sys.argv) < 2 else 2)
    COMMANDS[sys.argv[1]](*sys.argv[2:])
