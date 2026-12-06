# CLAUDE.md

Guidance for Claude Code and other agents working in this repository.

## What this repo is

A local bridge that lets Claude Code run on GitHub Copilot models. `bridge.py`
serves Anthropic's `/v1/messages` and drives Copilot SDK sessions behind it;
`claude-copilot.ps1` starts one bridge per Claude Code session and tears it
down afterwards. `probe_tool_order.py` and `check_tool_order.py` watch a
Copilot runtime defect (seen in CLI 1.0.73, not in 1.0.108) that decides
which models are allowed.

Read `STATUS.md` first (what is true today) and `TODONT.md` before proposing
anything structural. `docs/FEASIBILITY-2026-11-09.md` has the mechanism and
the measurements.

## Rules that bite here

- **Loopback only, token always.** The bridge hands out tool calls that the
  harness runs on this machine. `--host` refuses anything but loopback, and
  the bridge refuses to start without `BRIDGE_TOKEN` and answers 401 to any
  request without it. Do not add a LAN option or a no-token mode.
- **Verified models only.** Copilot CLI 1.0.73 paired parallel tool results
  by answer order on GPT models; a wrong pairing gives the model another
  file's contents with no error anywhere. `pairing_refusal()` in `bridge.py`
  decides, in this order: a `check_tool_order.py` verdict measured on the
  CLI the bridge runs (`ok` allows, `broken` refuses), then
  `VERIFIED_MODEL_PREFIXES` (`claude-` and `gpt-` today). Do not add a
  prefix to let a model in; run the check. A pin below CLI 1.0.108 takes
  `gpt-` out again.
- **The check takes its models from the SDK.** `check_tool_order.py` has
  no model list of its own. Do not give it one; `--models` is for a rerun.
- **A claim about the Copilot runtime carries the CLI version.** Before
  calling something a runtime defect, rerun on the latest SDK release.
  `TODONT.md` has what happened otherwise.
- **Keep the billing-header line out of the session's system prompt.**
  Claude Code's first system block is `x-anthropic-billing-header: ...`. A
  system prompt that starts with it never reaches a Claude model through
  Copilot: dropped whole, no error. `copilot_system()` drops metadata lines by
  shape (`name: k=v; k=v;`), not by name, and logs each name once (STATUS
  2026-12-03).
  Any change to how the system prompt is built gets the codeword check:
  that header, then "The codeword is X", on a `claude-` model. If the
  header changes shape and slips past, the bridge logs
  `system-prompt-missing` (billed input far below the system prompt's
  size; prompts of 4,000+ characters, first turn) and the launcher says so
  on exit. The check cannot see a drop where tool definitions outweigh the
  system prompt (the main `-p` session); the auto mode classifier, with no
  tools and a ~141k-character prompt, is the canary.
- **Auto mode's classifier runs on a `claude-` model only.** The bridge
  sends it to `--checker-model` (default `haiku`) whatever it asks for,
  recognised by no tools plus `CHECKER_IDENTITY`. GPT never reads the
  cache across its one-shot sessions: 6.5 credits a check against 0.07
  (STATUS 2026-12-06). Do not drop the prefix check to save a flag; if
  Claude Code changes the identity line, update `CHECKER_IDENTITY` from a
  dump (the bridge warns when a large tool-less request goes unrecognised).
- **Answer parked tool calls in the model's order,** one at a time. The loop
  in `plan_request` says why. Do not parallelise or reorder it.
- **The launcher has no `param()` block** and never calls `Set-Location`.
  Both are deliberate; `TODONT.md` has what went wrong otherwise.
- **Start the bridge with `.venv\Scripts\python.exe`, not `uv run`,** and
  kill the process tree (`taskkill /T`). The venv python is a launcher stub
  with the interpreter as its child; `uv` itself may be a winget link whose
  pid is gone at once.
- **No employer names, internal hostnames or personal paths** in anything
  committed. This repo is public.

## Validation

```powershell
uv sync --frozen
uv run python -m py_compile bridge.py probe_tool_order.py check_tool_order.py
uv run python tests/test_matching.py                   # offline, no credits
uv run python tests/test_allowlist.py                  # offline, no credits
uv run python tests/test_models.py                     # offline, no credits
uv run probe_tool_order.py claude-sonnet-5.5 8 reverse   # live, a few Copilot credits
.\claude-copilot.ps1 -p "Reply with the single word READY."
```

`tests/test_matching.py` (conversation matching with fake conversations),
`tests/test_allowlist.py` (verdicts against prefixes) and
`tests/test_models.py` (families, id mapping, Explore/Plan) are the offline
tests. Every other check above talks to the live Copilot
runtime and spends AI credits. A change to `bridge.py` is validated by a
`claude-copilot.ps1 -p` run that uses tools (Read, Edit, Bash), then checking
`logs/bridge-<date>-<time>-<port>.log` for `fresh` / `resume` / `continue`.
`fresh-flattened` in the middle of a session is the thing to chase, and
`system-prompt-missing` anywhere.

## Writing

- Non-trivial claims in `STATUS.md`, `TODONT.md` and `docs/` carry
  `[DOCUMENTED <source>]`, `[OBSERVED <date>]`, `[INFERRED]` or `[GUESS]`.
- Versions, CLI flags and API surfaces are looked up or measured before they
  are written down.
- `STATUS.md` is replaced, never appended to. `TODONT.md` gets an entry when
  something fails, with the numbers.
- Code style: flat control flow, named intermediates, fail loud, log the
  intention before the action, `file:line` on every log line.
