# TODO

Next steps, in order. What is true today is in `STATUS.md`; what failed is
in `TODONT.md`.

## For 2026-12-03

Done overnight (2026-12-02, numbers in STATUS.md and TODONT.md): pairing
verdicts for all 9 models (all ok), Plan through the switch, Sol against
Opus on a toy task, auto mode with the classifier on Sol, Haiku as small
model (not worth it), the log-once fix, and SDK 1.0.35 in a worktree
(branch `try/sdk-1.0.35`).

- [ ] **Interactive session with the new defaults.** `.\claude-copilot.ps1`
      in a real project, an hour. In the log, grep `subagent asked for`,
      `fresh-flattened`, `resuming although`. Note the AI credits used.
      The interactive TUI is the one thing that could not be run headless.
- [x] **SDK bump to 1.0.35** (CLI 1.0.112). Merged 2026-12-03, verdicts
      installed (STATUS).
- [x] **The classifier never hits the cache.** Cause found 2026-12-03:
      Claude models never got Claude Code's system prompt, the
      classifier's rules included, because it started with the
      billing-header line (STATUS). Fixed in the bridge; replays now read
      47,195 tokens from the cache per check. It was never about the
      classifier pushing the main session out of the cache.
- [x] **Rerun Opus against Sol.** Done 2026-12-04 (STATUS): Opus 8/8
      $7.67, Sol 6/8 $5.78, the same $0.96 per pass. Sol's two fails were
      one task, one mistake (removed a parameter the test uses).
- [x] **Default main model:** Sol, the owner's call on 2026-12-04 (same
      cost per pass as Opus). `-BridgeModel opus` for Opus.
- [ ] **Unusable classifier answers.** Cause of the empty ones found
      2026-12-06: Copilot's content filter on Sonnet, for credential
      exfiltration and privileged docker (STATUS). No retry; it repeats.
      Earlier notes: 6 of 113 classifier calls answered
      nothing on 2026-12-04 (1 of 102 before the fix), and Claude Code
      then refuses the Bash call (`auto_mode_unchecked`, run exits 1).
      2026-12-05, ~104 checks on Sonnet: no empty answer, but one run
      exited 1 the same way after a stage 1 and a stage 2 answer of 85 and
      91 tokens (STATUS). The bridge now logs odd finish reasons and the
      content filter flag (grep `finished with`), and dumps replies with
      `BRIDGE_DUMP_DIR`. Next time it happens with dumps on, read the
      stage 2 reply. Do not rewrite classifier replies in the bridge on a
      guess: an over-long stage 1 answer goes to stage 2 on Anthropic too.
- [x] **Classifier pinned to a checker model.** 2026-12-06: Haiku by the
      owner's call, `claude-` only (STATUS). Watch in real sessions for
      Haiku allowing something Sonnet would block; `-BridgeCheckerModel
      sonnet` is the stricter option.
- [ ] **Watch for behaviour changes on Claude models.** With the system
      prompt arriving, Claude models now get Claude Code's full
      instructions for the first time. Expect more tokens per fresh session
      (cached after) and different behaviour, possibly better. The auto
      mode classifier now has its rules, so it may block things it let
      through before.
- [x] **Auto mode classifier cost on GPT.** Measured 2026-12-05 with
      Copilot's own price: 6.5 AI credits a check on Sol against 1.0 on
      Sonnet; Sol never reads the cache across one-shot sessions. Not
      worth it (TODONT). The default (sonnet) stays.

## Backlog

1. An hour of real interactive work through `claude-copilot.ps1`. Watch the
   bridge log for `fresh-flattened` and `resuming although`, and note the
   AI credits used.
2. Work through "Open from that review" in `STATUS.md`. Skipping busy
   conversations in `find_conversation` is done (`89d8470`).
3. The "API Usage Billing" banner. Claude Code's header says
   `Opus 5.5 with medium effort · API Usage Billing` because an auth token
   is set. Users will read that as paying Anthropic; it is Copilot credits.
   Find out whether any setting or env var changes that text [GUESS: none].
   If not, say it in README, near the top.
4. ~~Auto mode on a GPT model.~~ Works (2026-12-02, STATUS); cost question
   moved up. Original note: The client-side classifier's first stage asks
   for a verdict in 64 tokens; magpie says a model that reasons anyway
   spends them on reasoning, gives no verdict, and Claude Code blocks the
   action (magpie `internal/gateway/automode.go`) [GUESS for Copilot GPT].
   Auto-verified only on claude-sonnet-5 so far. One headless run on a
   `gpt-` model with a Bash call the classifier judges; read the bridge
   log for the stage-1 reply.
5. WebSearch. Magpie measured Copilot's `/responses` running `web_search`
   itself for GPT models (2026-10-17, its `internal/gateway/search.go`),
   which does not reach us through the SDK. Find out whether the Copilot
   CLI has a built-in search tool the bridge could allow when Claude Code
   declares `web_search_20250305`, answered as Anthropic's
   `server_tool_use` / `web_search_tool_result` blocks. Look it up before
   building anything.
6. ~~Small model: Haiku.~~ Not worth it, TODONT. Original note: Copilot now offers `claude-haiku-5.5` [OBSERVED
   2026-12-02]. Haiku-class calls (titles, summaries) still go to
   `claude-sonnet-5.5`. Moving them to Haiku is cheaper; check the price
   and run a session before switching. It is now one word:
   `-BridgeSmallModel haiku`.
7. Blog post, then dev.to. Say plainly that GitHub's terms neither allow
   nor forbid this; OpenCode has a formal partnership, this has none.
   Screenshots: TUI mid-session with a tool call, the bridge log with
   fresh/resume/continue, the installer in Windows Sandbox. Crop the
   Copilot login name.
