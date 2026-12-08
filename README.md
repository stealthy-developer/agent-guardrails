# agent-guardrails

Deterministic, code-level guardrails for an autonomous AI agent: a kill switch, a session lock, an
owner-approval-gated spend cap, a task registry, and a plain-text audit log. About 200 lines of
dependency-free Python. No framework, no SDK, no service to sign up for -- copy one file in.

## Why

Most "don't let the agent do X" rules live in a prompt (a system prompt, a CLAUDE.md, an agent
instructions file). That works until a long conversation gets summarized, the agent reads untrusted
content that tries to override its instructions, or it just has an off turn. A rule enforced in code
doesn't care how convincing the agent's reasoning was that turn -- the agent calls this script for
anything that matters (spending money, starting a session, sending something external), and the script
can refuse the action outright.

This isn't hypothetical. It's the exact script that has been running a real (so far unprofitable) small
autonomous-agent-run business for several weeks, with a hard spending cap that has never been exceeded
and no unapproved spend, specifically because the agent never holds the ability to approve its own
spending -- only request it.

## What it gives you

- **Kill switch** -- one file. If it exists, every spend/session/external-action check refuses, instantly,
  for anyone with filesystem access. No agent cooperation required.
- **Session lock** -- stops two concurrent agent runs from double-acting, with a staleness timeout so a
  crashed run doesn't permanently jam things.
- **Owner-approval-gated spend** -- the agent can `request` a spend; only a passphrase-authenticated
  `approve` from the owner unlocks it; `spend` refuses anything over the approved amount or the hard cap.
- **Task registry** -- a simple add/start/done/blocked/cancelled task list the agent can use to track its
  own work.
- **Audit log** -- every action is timestamped and appended to a plain markdown file. "What did the agent
  actually do" is answerable by reading a file, not by trusting a conversation summary.

## Quick start

```bash
python guardrails.py init 50          # set a $50 hard spending cap
python guardrails.py status           # see current state
python guardrails.py request 10 "API credits for X"
python guardrails.py set-owner-pass   # owner sets a passphrase, once
python guardrails.py approve AP-001   # owner approves (asks for the passphrase)
python guardrails.py spend 10 AP-001 "API credits for X"
python guardrails.py kill             # emergency stop -- refuses everything until unkill
python guardrails.py unkill           # owner only (asks for the passphrase)
```

Wire your agent's own code/prompt to call `external-ok` before anything externally visible (sending a
message, publishing, deploying), and to go through `request`/`spend` for anything that costs money. The
script does the refusing; your agent just needs to actually call it and respect a non-zero exit code.

State is kept in a `.guardrails/` directory next to the script by default. Set the `GUARDRAILS_ROOT`
environment variable to point it at your repo root (or anywhere else) instead.

## What this is not

- Not a framework. It doesn't wrap your agent, your LLM calls, or your tools. It's a standalone script
  your agent's code calls at the moments that matter.
- Not a replacement for prompt-level instructions -- use both. This catches the cases where the prompt
  alone wasn't enough.
- Not a guarantee against a determined bad actor with full filesystem/shell access to bypass the checks
  entirely -- the threat model here is an agent that might act on bad reasoning or a prompt injection, not
  a sandboxed security boundary against arbitrary code execution.

## License

MIT -- see LICENSE.
