#!/usr/bin/env python3
"""Minimal example: a toy agent loop that goes through guardrails.py for a
spend decision and an external-action check. Run from this examples/
directory; it points GUARDRAILS_ROOT at itself so it doesn't touch any real
project state.

    python examples/demo_agent.py
"""
import os
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
GUARD = HERE.parent / "guardrails.py"
env = {**os.environ, "GUARDRAILS_ROOT": str(HERE)}


def run(*args):
    result = subprocess.run([sys.executable, str(GUARD), *args], env=env,
                             capture_output=True, text=True)
    print(f"$ guardrails.py {' '.join(args)}")
    print(result.stdout.strip())
    if result.returncode != 0:
        print(f"(exit code {result.returncode})")
    return result


print("=== Demo: an agent that wants to spend $10, with no approval yet ===")
run("init", "25")
req = run("request", "10", "demo: buy some API credits")
rid = req.stdout.strip()

print("\n=== The agent tries to spend before anyone approved it -- refused ===")
run("spend", "10", rid, "demo: buy some API credits")

print("\n=== Owner sets a passphrase and approves (will prompt interactively) ===")
run("set-owner-pass")
run("approve", rid)

print("\n=== Now the spend goes through ===")
run("spend", "10", rid, "demo: buy some API credits")

print("\n=== Owner hits the kill switch; every further action is refused ===")
run("kill")
run("request", "5", "this should be refused")
run("unkill")
