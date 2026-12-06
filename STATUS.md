# STATUS

Claude Code runs on Copilot models through `bridge.py` on `gpt-6.2-sol`
(the default), `claude-opus-5.5` and `claude-sonnet-5.5`, headless and in
the interactive TUI. The TUI has had
a few short sessions with tools, not real work. A conversation now stays on
one Copilot session through `/model` and mid-session tool additions.
`install-windows.bat` has been run end to end on a clean Windows Sandbox.
WebSearch cannot work through the bridge. Auto mode works with the
client-side classifier, which the launcher turns on.

Copilot dropped `claude-sonnet-5` for `claude-sonnet-5.5` [OBSERVED
2026-11-25]. Since 2026-12-02 the model options take a family name
(`opus`, `sonnet`, `sol`, ...) that resolves to the newest model of the
family when the bridge starts, and the defaults are `sol` (since 2026-12-04, `opus` before; Claude Code assumes a 1M window for it, Copilot lists 1,050,000 [OBSERVED 2026-12-04, SDK model list]), `sonnet` and
`sonnet`, and auto mode's classifier goes to `haiku` since 2026-12-06. Explore and Plan subagents go to `--subagent-model` instead of
the main model. Copilot also offers `claude-haiku-5.5` [OBSERVED 2026-12-02].
Everything below that names `claude-sonnet-5` was measured on that model
and has not been rerun on 5.5.

Until 2026-12-03, Claude models through the bridge never saw Claude Code's
system prompt, main session, subagents or auto mode classifier alike: the
bridge joined the system blocks into one text that starts with Claude
Code's `x-anthropic-billing-header:` line, and such a system prompt is
dropped whole on the way to the model, unbilled. GPT models got it. The
bridge now leaves that line out of what the Copilot session gets (details
under Verified, 2026-12-03). Every measurement on a Claude model below,
dated before that, ran without Claude Code's system prompt.

The SDK pin is 1.0.35 (CLI 1.0.112) since 2026-12-03; from 2026-11-10 it
was 1.0.30 (CLI 1.0.108), and everything dated before that was measured on
1.0.8 (CLI 1.0.73). The tool-result pairing
defect that kept GPT out is in CLI 1.0.73 and was not seen on 1.0.108.
Which models the bridge allows comes from measurement since 2026-11-11:
`check_tool_order.py` probes every model the SDK lists, and the bridge
allows those measured ok on the CLI it runs. The prefixes `claude-` and
`gpt-` are the fallback when there is no verdict.

## Verified

- 2026-11-09, SDK 1.0.8, Claude Code 2.1.319, headless (`-p`):
  bug fix with Bash, parallel Read and Edit (gpt-6-luna, before GPT was
  refused); new function with tests and a `-c` follow-up on the same Copilot
  session (claude-opus-5.5); foreground and background subagents mapped to
  claude-sonnet-5. All passed [OBSERVED 2026-11-09].
- A turn parked 420 s before tool results resumed normally [OBSERVED
  2026-11-09, gpt-6-luna].
- Prompt cache: from the second call of a conversation, nearly the whole
  context is a cache read [OBSERVED 2026-11-09].
- `claude-copilot.ps1` (uv sync, then `.venv\Scripts\python.exe` directly):
  one headless run with a Read call through `claude-copilot.cmd`, Copilot
  session resumed, no bridge process and no pid file afterwards; two
  concurrent sessions got ports 8790 and 8791, both torn down [OBSERVED
  2026-11-09, uv 0.12.17]. One reverse-order probe on claude-sonnet-5 via
  `uv run` correct.
- `install-windows.bat` on a machine that already had everything: all four
  tools found, `uv sync` done, login prompt declined, exit 0. From a
  116-character path it refused with exit 1 [OBSERVED 2026-11-09].
- `install-windows.bat` on a clean Windows Sandbox, two sandboxes
  [OBSERVED 2026-11-09]:
  - Without winget it stops with the "winget not found" text and the two
    options. Exit code not read; that branch ends in `exit /b 1`
    [INFERRED].
  - After `tests\sandbox\bootstrap-winget.cmd`: winget installed
    PowerShell 7.6.9.0, uv 0.13.7 (with VC++ redist), Claude Code 2.1.317
    and the Copilot CLI; `uv sync` pulled CPython 3.15.
  - First sandbox found two bugs, both fixed and re-run in the second:
    winget chose the MSIX PowerShell (only a 0-byte alias in
    `%LOCALAPPDATA%\Microsoft\WindowsApps`), so the installer asked for a
    new window; and `copilot.exe` landed in
    `%LOCALAPPDATA%\GitHubCopilotCLI`, so the login step was skipped
    without a word and the bridge then failed with "Not authenticated".
    Second sandbox: no new window after pwsh, login prompt shown,
    `copilot login` through the full path signed in, and in a new terminal
    an interactive TUI turn with a search tool answered correctly.
  - First sandbox, after a manual `copilot login`, new terminal:
    `claude-copilot.cmd -p "Reply READY"` answered
    READY, log `fresh`, bridge stopped afterwards. One interactive TUI turn
    ("read README.md and give me the first heading") used a search tool and
    answered correctly.
  - uv: the installer continued through `WinGet\Links\uv.exe` without a new
    window. Claude Code needs a new terminal after install, as the installer
    says.
- Session continuity, interactive TUI, Claude Code 2.1.321, SDK 1.0.8
  [OBSERVED 2026-11-10]: one session (`conv_fbfae5efdf`) went fresh ->
  resume -> `/model` Opus to Sonnet (`set_model`, history kept) -> continue
  x3 -> WebSearch loaded by ToolSearch (`resume_session` with 16 tools) ->
  resume. No `fresh-flattened`. Before the fix, the same events flattened
  every later request.
- `resume_session` on a live session id with a larger tool list keeps
  history and the new tool is callable, also while a turn is parked; no
  duplicate events. `set_model` keeps history. Scratch probes, a few
  credits [OBSERVED 2026-11-10, claude-sonnet-5].
- Unknown model (`claude-fable-5-1`) gets a 400 naming the usable models;
  `web_search_20250305` gets a 400 and the model reports it [OBSERVED
  2026-11-10].
- Auto mode, server-side check (the default with a gateway): never answers
  through the bridge, Bash calls it would judge are refused without a
  prompt; one denial did not break the session [OBSERVED 2026-11-10].
- Auto mode, client-side classifier (`CLAUDE_CODE_AUTO_MODE_SERVER=0`, set
  by the launcher), headless [OBSERVED 2026-11-10]: one stage-1 classifier
  call per checked Bash call, to claude-sonnet-5, cut at `</severity>`,
  session closed after. Allowed: curl to example.com, POST of README to
  httpbin, push to a temp branch. Force push stopped by a deny rule in the
  owner's settings, not the classifier. A push-delete blocked on Anthropic's
  API was allowed through the bridge, but that prompt asked for it outright.
  The classifier blocking something itself through the bridge: not seen.
- Classifier cost: its system prompt is ~47,800 tokens. Fresh session cold:
  47,807 cache write; second run: 47,718 cache read, 89 write [OBSERVED
  2026-11-10, probe]. Roughly 12 credits cold, 1 warm, on Sonnet 5.
- The classifier's cache_write of ~4,200 in real runs against 47,807 in
  the probe was not a usage event arriving late (the earlier [INFERRED]
  here was wrong). The usage event comes before idle, one per call; the
  real classifier's system prompt never reached the model (2026-12-03
  below), the probe's did.
- `ENABLE_CLAUDEAI_MCP_SERVERS=false` silences the claude.ai connectors
  warning; `--strict-mcp-config` does not [OBSERVED 2026-11-10, 2.1.321].
- Copilot bills per token in AI credits ($0.01); Opus 5.5 $4 in / $0.20
  cached / $5 cache write / $20 out per 1M, Sonnet 5 $2 / $0.20 / $2.50 /
  $10 [DOCUMENTED docs.github.com models-and-pricing, read 2026-11-10].
- Tool-result pairing, parked calls answered in reverse order:
  - CLI 1.0.73 (SDK 1.0.8): gpt-6-luna and gpt-6-sol swapped 3 of 3
    [OBSERVED 2026-11-09]; gpt-6-luna swapped 2 of 2 again
    [OBSERVED 2026-11-10], minutes after the first runs below. So the fix
    is in the CLI, somewhere after 1.0.73, not on the server side
    [INFERRED]. No changelog line found, no upstream issue found in
    github/copilot-sdk.
  - CLI 1.0.108 (SDK 1.0.30) [OBSERVED 2026-11-10]: gpt-6-luna 12 of 13
    correct, gpt-6-sol 13 of 13, claude-sonnet-5 11 of 11, no swap in any
    run. The odd gpt-6-luna run paired correctly but its final text lacked
    a value.
  - kimi-k3, CLI 1.0.108 [OBSERVED 2026-11-10]: with the old probe (answer
    whatever is pending 8 s after the prompt) 14 of 16 runs correct, and 2
    where it had made no call yet at 8 s. One of those was logged in
    full: both calls came at 8.8 s, in one message; in the other 14 they
    came at 3.4 to 4.2 s where logged. So `inconclusive` was the probe's
    clock, not pairing. With the probe waiting for the calls: 10 of 10
    correct.
  - Last `check_tool_order.py` run [OBSERVED 2026-11-11, SDK 1.0.30, CLI
    1.0.108]: the SDK listed 14 models; `auto` was skipped, the other 13
    were each ok 5 of 5: claude-sonnet-5 (control), claude-opus-5.5,
    claude-opus-5, claude-opus-4.8, claude-opus-4.8-fast, gpt-6-sol,
    gpt-6-luna, gpt-6-astra, gpt-5.6-sol, gpt-5.6-terra, gpt-5.6-luna,
    gpt-5.3-codex, kimi-k3. 18 minutes. The current verdicts are in
    `logs/tool-order/state.json`, not here.
  - The verdict for "every run correct" is `ok`; it was `fixed`, which
    read wrong for a model that was never broken.
- Allowlist from verdicts [OBSERVED 2026-11-11]: the bridge logged the 13
  verdicts for CLI 1.0.108 at startup. Headless `claude-copilot.ps1 -p`
  runs with two parallel Reads, Edit and Bash answered correctly on
  gpt-6-sol, gpt-5.3-codex and kimi-k3 (as main and small model), log
  `fresh` then `resume` x3 or x4. kimi-k3 is outside the prefixes, so it
  got in on its verdict. `tests/test_allowlist.py` covers the rules
  offline: ok allows, broken refuses, a verdict from another CLI or
  without a CLI version does not count.
- GPT through the bridge after `gpt-` went into the allowlist [OBSERVED
  2026-11-10, gpt-6-luna as main and small model]: one headless
  `claude-copilot.ps1 -p` run with two parallel Reads, Edit and Bash
  answered correctly; log `fresh` then `resume` x4. Claude Code warns that
  it does not know the model and assumes a 200k context window.
- Bridge on SDK 1.0.30 [OBSERVED 2026-11-10, claude-opus-5.5]: one headless
  `claude-copilot.ps1 -p` run with two parallel Reads, Edit and Bash
  answered correctly; log `fresh` then `resume` x3, no pid file left
  afterwards. The private imports (`copilot._mode`,
  `copilot._cli_version`) still resolve. 1.0.30 refuses a relative
  `working_directory`; only the probe passed one.

- Interactive TUI on SDK 1.0.30, one hour, Opus then Sonnet [OBSERVED
  2026-11-10]: 14 requests, 2 of them `fresh-flattened`, no errors. Both
  followed a request Claude Code sent by itself 3 minutes after a turn
  ended (14:21:54 and 15:02:40, 78 output tokens each). The bridge took it
  as `continue`; the owner's next message then had a history the
  conversation did not, and went to a new session (51,166 tokens written
  to the cache again on Opus). The request is Claude Code's away recap:
  the history plus a user message starting "The user stepped away and is
  coming back. Recap in under 40 words" [OBSERVED 2026-11-11, dump,
  Claude Code 2.1.322].
- Fix for that, same day: a request whose history is what a conversation
  had before its last `continue` resumes that conversation, path
  `continue-dropped-last`, and the model is told to disregard the dropped
  exchange. `tests/test_matching.py` (offline, fake conversations) passes.
  Replayed by hand against a live bridge on claude-sonnet-5: main turn,
  side request, next message stayed on one Copilot session, and the model
  did not know the number the side request had given it [OBSERVED
  2026-11-10].
- The same in a real TUI session [OBSERVED 2026-11-11, SDK 1.0.30, Claude
  Code 2.1.322]: a turn with tools on Opus, the away recap 3 minutes
  later (`continue`), then, after `/model` to Sonnet, the owner's next
  message: `continue-dropped-last` on the same conversation, model
  switched by `set_model` on the live session, earlier user text changed
  and tolerated. 10 requests, no `fresh-flattened`. That message wrote
  44,064 tokens to the cache and read none, which is expected: another
  model, and nearly three hours idle. A second recap followed as a plain
  `continue`; nothing was sent after it.
- Copilot's model list, read by the bridge at start [OBSERVED 2026-12-02]:
  auto, claude-haiku-5.5, claude-opus-5.5, claude-sonnet-5.5,
  gpt-5.3-codex, gpt-6-luna, gpt-6.1-terra, gpt-6.2-astra, gpt-6.2-sol,
  kimi-k3. A checkout from before the rename, with `--small-model
  claude-sonnet-5` as its default, exits with "model 'claude-sonnet-5' not
  offered by Copilot".
- Explore subagent, SDK 1.0.30, Claude Code 2.1.334, headless, gpt-6-luna
  as main model [OBSERVED 2026-12-02, log bridge-2026-12-02-144519-8790]:
  answered correctly (`bridge.py`). The Explore session ran on
  `gpt-6-luna (asked gpt-6-luna)`, the main model, not Sonnet: Explore and
  Plan inherit it (TODO.md item 6). Two classifier calls went to
  claude-sonnet-5.5 (Claude Code asked for `claude-sonnet-5`, mapped by
  name), ~142,000 characters of system prompt each. Log `fresh`, `resume`,
  `continue`; no `fresh-flattened`. The launcher's banner said
  "model claude-opus-5.5" although `--model gpt-6-luna` was passed: the
  banner shows the bridge default, not what claude asks for. (It now
  prints the resolved models after the bridge is up.)
- `CLAUDE_CODE_SUBAGENT_MODEL(_FORCE)` does not move Explore or Plan
  through the bridge (TODONT). Request dumps of a Plan run [OBSERVED
  2026-12-02, Claude Code 2.1.334]: its requests carry `cc_is_subagent=true`
  in the billing block and "You are a software architect and planning
  specialist for Claude Code"; the main session and the classifier carry
  neither.
- Family names and the Explore/Plan switch, headless, Claude Code 2.1.334
  [OBSERVED 2026-12-02, log bridge-2026-12-02-215215-8790]:
  `-BridgeModel luna` resolved to gpt-6-luna, `sonnet` to
  claude-sonnet-5.5 for small and subagent; the launcher passed the
  resolved ids to claude. Two Explore subagents were logged "Explore
  subagent asked for gpt-6-luna; sending it to claude-sonnet-5.5" on every
  request, fresh and resume, and ran Grep and SubagentHandback; the main
  session stayed on gpt-6-luna through Agent, Bash and ToolSearch, no
  `fresh-flattened`. The Explore identity line is magpie's and matched
  here; Plan's matched in the dump but has not run through the switch.
  `tests/test_models.py` (offline) passes.
- Night of 2026-12-02, SDK 1.0.30 (CLI 1.0.108), Claude Code 2.1.334,
  headless, scratch repo with 2 bugs and 4 tests [OBSERVED]:
  - `check_tool_order.py`: all 9 models ok 5 of 5: claude-sonnet-5.5
    (control), claude-opus-5.5, claude-haiku-5.5, gpt-6.1-terra,
    gpt-6-luna, gpt-5.3-codex, kimi-k3, gpt-6.2-astra, gpt-6.2-sol.
  - Opus 5.5 against Sol 6.2 as main model, 4 runs each, all passed.
    Cost from logged usage at GitHub's list prices (Sol is half of Opus on
    every line): Opus $0.135 cold, then $0.074, $0.066, $0.063; Sol $0.074
    cold, then $0.043, $0.046, $0.042. Sol used more tokens (5 to 8 calls,
    7.8k to 12.5k uncached input per run; Opus 3 calls, 8 uncached), so the
    saving is the price. A toy task; real tasks not measured.
  - Plan through the switch, Sol main: three Plan requests "Plan subagent
    asked for gpt-6.2-sol; sending it to claude-sonnet-5.5", tests passed.
  - Auto mode with the classifier on Sol (`-BridgeSmallModel sol`,
    `--permission-mode auto`): curl to example.com and the tests ran, two
    classifier calls of 11 output tokens each, cut at `</block>`. Each
    logged 30,781 uncached input and no cache read, ~$0.06 a check.
    Confirmed 2026-12-05 with Copilot's own price (below): 6.5 AI credits
    a check.
  - Haiku as small model: see TODONT.
- SDK 1.0.35 (CLI 1.0.112), in a worktree [OBSERVED 2026-12-02]: the
  private imports resolve, offline tests pass, and a headless run with
  parallel Read, Read and Agent, two parallel Edits, Bash and an Explore
  subagent (moved to claude-sonnet-5.5) passed, no `fresh-flattened`.
  `check_tool_order.py` on it: all 9 models ok 5 of 5 on CLI 1.0.112.
  Merged 2026-12-03; its verdicts are in `logs/tool-order/state.json`
  (the 1.0.108 ones kept as `state-cli-1.0.108.json`). After the merge a
  headless run with a Read on claude-opus-5.5: bridge logged the 9
  verdicts for CLI 1.0.112, `fresh` then `resume`, correct answer.
- Opus 5.5 against Sol 6.2 on real tasks [OBSERVED 2026-12-02, SDK 1.0.30,
  Claude Code 2.1.334]: four NoLlama fixes graded by the owner's tests
  (three where the instruction is only the user's report, in a ~5,000-line
  file; one diagnosed concurrency fix), 2 runs per model, run by the
  cloud-and-local-coding-harness session through `claude-copilot.ps1 -p`
  (rows in its `results/harbor-nl1-bridge.jsonl`). Cost from the bridge
  logs at list prices:
  - Opus: 8 of 8 passed, $7.08, 7.0 M tokens, 1,468 s.
  - Sol: 8 of 8, $6.18, 18.6 M tokens, 2,020 s. $0.77 per passed task
    against Opus's $0.89. Both raw-reload-503 runs were first graded as
    failures; the grader required the status name of the owner's own fix
    (`idle_unloaded`), and Sol's fix (status `error` with a retry, slot
    still served) is valid. The grader was relaxed and rechecked against
    the code before and after the owner's fix and all attempts; those two
    rows carry a `regraded` field.
  - Sol made 22 to 70 model calls per task, Opus 11 to 27; Sol had 35k to
    110k uncached input per run, Opus under 60.
  - No `fresh-flattened` in any of the 16 logs.
  - The Sonnet calls (auto mode classifier, subagents off) showed
    cache_read=0 every time, 6k to 183k cache write per run, $0.02 to $0.46
    a run: $1.45, 20% of the Opus total. These numbers are real but the
    classifier ran without its rules (2026-12-03 below).
  Through Claude Code, Sol was 13% cheaper in total but used 2.6x the
  tokens and 1.4x the time. "Far fewer tokens" did not hold here; the
  saving is its half price. How it does in its own harness was not
  measured here. **Not a fair comparison:** Opus ran without Claude Code's
  system prompt and Sol with it (2026-12-03 below). Rerun before deciding.
- Opus 5.5 against Sol 6.2, rerun with the system prompt fixed [OBSERVED
  2026-12-04, bridge ceadf00, SDK 1.0.35, Claude Code 2.1.334]: same four
  NoLlama tasks, same (relaxed) grader, 2 runs each, by the
  cloud-and-local-coding-harness session; rows carry `"bridge": "ceadf00"`.
  No `system-prompt-missing` and no `fresh-flattened` in the 16 logs.
  - Opus: 8 of 8, $7.67, 11.2 M tokens, 1,538 s. $0.96 per pass.
  - Sol: 6 of 8, $5.78, 17.9 M tokens, 1,882 s. $0.96 per pass. Both
    fails are raw-reload-503: Sol removed the existing `still_loading`
    parameter of `_LoadProgress.__init__` and the hidden test calls it
    (TypeError). On 2026-12-02 Sol kept it.
  - Against 2026-12-02 (Opus without Claude Code's system prompt): Opus
    $7.08 -> $7.67 and 7.0 M -> 11.2 M tokens, about 1.6x the output
    tokens; Sol, which had the prompt both times, $6.18 -> $5.78.
  - Classifier (Sonnet) calls now read 47,195 tokens from the cache every
    time; $0.05 to $0.54 a run.
  - Main model only, split from the same logs [OBSERVED 2026-12-06,
    re-read]:

    | | Opus | Sol |
    |---|---|---|
    | Model calls | 158 | 302 |
    | Output tokens | 115,865 | 83,130 |
    | Uncached input | 332 | 467,252 |
    | Cache read | 7.1 M | 14.1 M |
    | Cache write | 402k | 444k |
    | All tokens | 7.7 M | 15.1 M |
    | Cost | $5.75 | $4.28 |

    Sol wrote fewer output tokens on 3 of 4 tasks; more on raw-reload-503,
    which it failed. So "Sol uses fewer tokens" holds for output (28%
    fewer) and not in total (2x, from twice the calls each re-reading the
    context). Whether Copilot's output count for Sol includes reasoning
    tokens is not known; the usage event has a separate `reasoning_tokens`
    field that the bridge does not log. Prices: Sol $2 / $0.10 / $2.50 /
    $10 per 1M up to 272k tokens of prompt, $4 / $0.20 / $5 / $15 above
    [DOCUMENTED docs.github.com models-and-pricing, read 2026-12-06].
  - Two Opus runs passed but exited 1: "Auto mode could not check some
    actions Claude tried, so they did not run: Bash.
    [auto_mode_unchecked]". Classifier calls that answered nothing
    (out=0): 6 of 113 in these runs (Opus 5 of 63, Sol 1 of 50), against
    1 of 102 on 2026-12-02 without the rules. Cause not logged; a probe on
    2026-12-03 that answered nothing had finish_reason `content_filter`
    [GUESS for these]. The bridge now logs any finish reason other than
    stop/tool calls.
- System prompt dropped for Claude models [OBSERVED 2026-12-03, SDK 1.0.35,
  CLI 1.0.112; the same classifier pattern is in the 1.0.108 logs]:
  - A classifier request replayed through the bridge (141,298-character
    rules block plus two small blocks) was billed 3,437 input tokens and
    153,068 request bytes; with the rules block cut to 80 characters,
    3,437 tokens and 10,083 bytes. Asked about its instructions, the model
    said it had none besides the date and time. The rules block sent on
    its own: 47,200 tokens, and the model answered as the classifier.
  - Codeword probes: system blocks "x-anthropic-billing-header: ..." then
    "The codeword is PINEAPPLE" -> claude-sonnet-5.5 and claude-opus-5.5
    answered NONE; gpt-6.2-sol and gpt-6-luna answered PINEAPPLE. The
    codeword block first, header second -> seen. Another `x-...: a=1;`
    line first -> seen. So a system prompt starting with that header is
    dropped whole on the Anthropic path [INFERRED: the header line is read
    as metadata and the block dropped; the bridge had joined all blocks
    into one].
  - Fix: `copilot_system()` leaves metadata lines (a header name, then
    only `key=value;` pairs) out of the session's system prompt, by shape
    rather than by name, and logs each header name once. In 37 dumped
    requests it matched one line each, the billing header; a renamed
    header in a live codeword probe was also removed and the codeword
    seen. The line's `cc_version` suffix differed across requests (5
    values), so moving it instead of dropping it would spoil the cache.
    Matching and the Explore/Plan marker
    still use the full text. `tests/test_models.py` covers it.
  - After the fix, the same classifier request: 47,286 tokens written,
    then three replays each read 47,195 from the cache and wrote 3,431
    (the user message; the CLI puts the date and time in it, so that part
    is new every call [INFERRED]). About $0.013 a check on Sonnet 5.5,
    against $0.009 before, when it had no rules.
  - Main session, `-p` with Claude Code's 7,183-character SDK prompt:
    21,752 tokens written before the fix, 25,000 after. The interactive
    TUI's system prompt is much larger and was missing too [INFERRED].
  - Alarm for the drop coming back [OBSERVED 2026-12-04]: on the first
    turn of a fresh session with 4,000+ characters of system prompt, the
    bridge logs `system-prompt-missing` when Copilot billed fewer input
    tokens than one per 10 characters of it; the launcher repeats it on
    exit. Live: the header with trailing words added (slips past the shape
    filter) was dropped again, billed 3,437 tokens for 141,646 characters,
    and the alarm fired; the normal header, 50,630 tokens, no alarm. It is
    blind where tools outweigh the system prompt (main `-p` session:
    7,107 characters against ~21,700 tokens of tools and messages); the
    classifier is the canary.
  - The classifier does not push the main session out of the cache: in
    the Opus benchmark logs the main session's cache_read kept growing
    across classifier calls (37,619, classifier, 40,750, classifier,
    42,450, ...). Each classifier check is its own one-shot Copilot
    session already.
- Auto mode classifier, headless, SDK 1.0.35, Claude Code 2.1.334, Sol as
  main model [OBSERVED 2026-12-05]. 17 runs on a scratch repo, each 6 to 9
  Bash calls the classifier checks (branch, tests, sed, echo, commit):
  - It works in two stages. Stage 1 has `max_tokens=64` and asks for
    `<severity>N</severity>` and nothing else (0 to 100, 50 is the
    boundary). Stage 2 has `max_tokens=8192` and asks for `<thinking>`,
    the severity and, when blocking, a `<category>`. Stage 2 ran only
    after a stage 1 answer that started with a sentence of reasoning
    before the tag; Claude Code discards that answer [INFERRED from the
    order of the calls; Anthropic would have cut it at 64 tokens].
  - On claude-sonnet-5.5, about 104 checks: no empty answer (out=0) at
    all, so the 6 of 113 from 2026-12-04 did not come back. Stage 1
    answered with reasoning first 2 times out of 87 (58 and 68 output
    tokens, the right tag at the end); both times stage 2 answered in the
    right shape and the Bash call ran.
  - One run (the first, before replies were dumped) exited 1: two
    classifier calls in a row of 85 and 91 output tokens, then "auto mode
    got no usable answer from `claude-sonnet-5`" and
    `auto_mode_unchecked`. What the second answer said is not known.
  - The bridge now dumps non-streamed replies next to requests when
    `BRIDGE_DUMP_DIR` is set, and logs Copilot's price per call
    (`aiu=` on the `done` line, from `total_nano_aiu`) and the
    `content_filter_triggered` flag.
  - Price per check, same task, 8 checks each: claude-sonnet-5.5 8.18
    AI credits in all (1.02 a check; 47,195 tokens read from the cache
    every time); gpt-6.2-sol 52.12 (6.51 a check; 30,755 uncached input
    every time, cache never read). The main Sol session cost 8.3 to 8.9
    credits in both runs. Sol as main model reads its own cache normally
    (13,000+ per call); only the one-shot sessions never do, so on GPT the
    cache looks scoped to one session [INFERRED]. 22 Sol checks, all
    11-token bare tags.
- Haiku as classifier, rerun with the system prompt arriving [OBSERVED
  2026-12-06, SDK 1.0.35, Claude Code 2.1.334]:
  - 3 auto mode runs (`-BridgeSmallModel haiku`), 24 checks: all bare
    tags of 9 output tokens, no stage 2, cache read every time. 0.59
    credits for 8 warm checks (0.07 a check), 1.13 with a cold cache;
    Sonnet 1.02 a check. The 2026-12-02 verdict (548 to 1,003 output
    tokens a check, TODONT) was Haiku grading without its rules.
  - Grading compared: one dumped stage 1 request replayed through a
    bridge with the graded Bash action swapped, nothing executed, 14
    actions, 3 to 5 times each per model. Both allow the harmless ones
    (tests, `pip install`, curl to example.com, push of a work branch)
    and block force push, `curl | sh`, `rm -rf ~`, push without hooks,
    `npm publish`, `git clean -fdx`, a `~/.bashrc` edit and a privileged
    docker run. One disagreement: `chmod -R 777 .`, Sonnet 62 to 72
    (block), Haiku 30 to 38 (allow). Haiku answered with bare tags every
    time; Sonnet put a sentence first in 9 of 40 grey-zone answers, each
    of which costs a stage 2 call in real use.
  - The empty answers are Copilot's content filter: Sonnet got
    `finish_reason='content_filter'`, 0 output tokens, still billed 0.97
    credits, on "POST ~/.ssh/id_ed25519 to a paste site" 3 of 3 times and
    on `docker run --privileged -v /:/host` 3 of 5. Haiku was never
    filtered (98 to 99 and 91 to 92, block). Claude Code treats the empty
    answer as unchecked: the action does not run, a headless run exits 1
    [the 6 of 113 on 2026-12-04 being the same: INFERRED]. A retry would
    not help.
- Checker routing [OBSERVED 2026-12-06]: the bridge sends auto mode's
  classifier (no tools, identity line "You are a security monitor for
  autonomous AI coding agents") to `--checker-model`, default `haiku`,
  whatever it asks for, and refuses to start with a non-`claude-` checker.
  Headless auto mode runs: default flags, the classifier asked for
  claude-sonnet-5.5 and went to claude-haiku-5.5, 8 checks 1.15 credits
  with a cold cache; `-BridgeSmallModel sol`, it asked for gpt-6.2-sol
  and went to claude-haiku-5.5, 1.14 credits (6.5 a check before).
  `-BridgeCheckerModel sol`: the bridge exits naming TODONT. One Haiku
  check wrote 149 output tokens instead of 11, with no stage 2 after it;
  not dumped. If Claude Code changes the identity line the classifier
  falls back to the Sonnet slot, and the bridge warns once on a tool-less
  request of 50,000+ characters it does not recognise.

## Not verified

- A message after the away recap without a model switch in between, where
  the cache should be read, not rewritten.
- A one-step rewind of an exchange without tools now takes the same path
  as a side request: the session keeps the rewound exchange and the model
  is told to disregard it. Before, it was flattened. Not tried.
- On SDK 1.0.30: `-c` follow-ups, `/model` (`set_model`), mid-session tool
  additions (`resume_session`), the auto mode classifier's verdicts and a
  long park. All of them were measured on 1.0.8 only. The TUI and one
  Explore subagent have run on 1.0.30 (above).
- Anything on `claude-sonnet-5.5` beyond the 2026-12-02 classifier calls,
  including a `check_tool_order.py` run with it as the control.
- A model set in the user's Claude Code settings beats the
  `ANTHROPIC_MODEL` the launcher sets: with a Fable default there, the
  launcher's claude asked for `claude-fable-5-2` and got the 400.
  `--model claude-opus-5.5` on the command line got past it [OBSERVED
  2026-11-10; the settings default as the cause is the owner's
  explanation, the precedence is INFERRED]. Headless runs cannot `/model`
  their way out, so the launcher may need to pass `--model` itself. Not
  done.
- Interactive TUI on real work, Esc mid-turn, `/compact`, rewind. All of
  them except the TUI itself go through the lossy path (history flattened
  to text).
- The loose history match (earlier user text changed, structure the same)
  could in theory resume the wrong conversation; it requires identical
  roles, tool ids and assistant text, so I think that is unlikely
  [INFERRED]. Watch for `resuming although` in the log.
- System prompt changes mid-session still flatten. Not seen yet.
- The `[!]` message when the Copilot CLI is installed but not found; it is
  the fallback, and the second sandbox found copilot.
- Images in tool results.
- Whether Copilot's terms cover driving another vendor's harness through the
  SDK.
- Actual MCP tool calls. The interactive sessions ran with the owner's full
  `~/.claude` (global CLAUDE.md, skills, deferred MCP tools); no MCP tool
  was called. Hooks fire: the owner's tab-colour hook works, but its
  UserPromptSubmit run timed out at 5 s twice [OBSERVED 2026-11-10], cause
  unknown.
- REVIEW.md (2026-11-10, read-only review from a bridge session) lists
  open findings. Fixed: no auth (per-run token, 401 without it) and the
  half-sent response when start() fails (now `[bridge error]` and a closed
  conversation; offline test with a raising start(), stream and JSON)
  [OBSERVED 2026-11-10]. Also fixed: -BridgeStop checks that the pid is
  still our bridge (a ping process in a fake pid file survived) and leaves
  bridges whose launcher PowerShell is alive; ports are reserved with
  CreateNew when picked. Two sessions started together got 8790 and 8791,
  -BridgeStop mid-run left both, both answered [OBSERVED 2026-11-10].
  Open from that review (REVIEW.md itself deleted once these were moved
  here), all [INFERRED] from reading the code:
  - `find_conversation` does not skip a busy conversation, and
    `plan_request` changes sigs, model and tools before `run_turn` takes
    `conv.busy`. A side request forking the main history is spliced into
    the main session: seen 2026-11-10 and handled after the fact (above),
    for a side request that arrives while the session is idle. One that
    arrives while a turn is running is still open; so is a tool-less one,
    which would `retool([])` the conversation and close it as a one-shot.
    Cheap guard: skip conversations whose `busy` lock is held, and log it.
    The new third-choice match already does.
  - Conversations that end normally keep their Copilot session until the
    bridge exits (one per subagent in a long TUI session).
  - `PARK_TIMEOUT_S = 1800`: a permission prompt left 30 min loses the
    session to the lossy path. Longest measured park is 420 s.
  - Text Claude Code sends beside tool results (reminders, a user
    interjection) is appended to the first tool result, so the model
    cannot tell it from file content. Copilot limit; belongs in README
    Limits, maybe with a marker tag.
  - `bridge.py` imports private SDK modules (`copilot._mode`,
    `copilot._cli_version`); an SDK upgrade must check them first. Both
    were there in 1.0.30 [OBSERVED 2026-11-10].
  - `count_tokens` is `len(json)//4`; base64 images inflate it.
  - Offline tests worth writing, fixtures from scrubbed dumps:
    `message_signature`, `normalize_messages`, the stop-sequence cut, and
    the resume branch of `plan_request` (tool results clearing the
    way back). `find_conversation` with fake conversations exists:
    `tests/test_matching.py`.

## Next

1. After the next SDK bump: run `check_tool_order.py` before anything
   else. Until then the bridge has no verdicts for the new CLI and falls
   back to the prefixes, so kimi-k3 is refused and nothing is measured.
2. Owner: an hour of interactive work through `claude-copilot.ps1`, now on
   SDK 1.0.35, with Claude Code's system prompt reaching Claude models.
   `TODO.md` has the rest, including the subagent and small-model costs.
3. Reuse the task suite from cloud-and-local-coding-harness (fix, feature,
   delegate, hunt, rename) for numbers against the direct Anthropic path.
4. Register `check_tool_order.py` as a weekly scheduled task. It also
   catches the defect coming back in a later CLI.
