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
- [ ] **Decide the SDK bump to 1.0.35** (CLI 1.0.112). Branch
      `try/sdk-1.0.35` has the pin change. Its pairing check and a
      tools run are in STATUS.md. If both are clean: merge, and copy its
      `logs/tool-order/state-cli-1.0.112.json` over `state.json` (the bridge only trusts
      verdicts for the CLI it runs).
- [ ] **Default main model: Opus or Sol?** Measured 2026-12-02 (STATUS):
      both 8/8 on four real NoLlama fixes; Opus $7.08 and 1,468 s, Sol
      $6.18 and 2,020 s with 2.6x the tokens. Sol is 13% cheaper and
      slower. Your call; two runs per task is thin.
- [ ] **The classifier never hits the cache.** Every Sonnet classifier call
      in the 16 benchmark runs had cache_read=0, and they were 20% of the
      Opus total. In November the second classifier run read 47,718 from
      the cache (STATUS). Find out what changed: the bridge makes and
      closes a Copilot session per tool-less request, the transcript
      grows each call, or the usage numbers for one-shot calls are wrong.
      Copilot's billing page for the day would settle the last one.
      **2026-12-02 night:** 11 dumped classifier requests had the same
      system prompt byte for byte (141,522 chars, `cache_control`
      ephemeral) and the same first message, so the prefix is cacheable.
      The logged cache_write (2k to 16k per call) is far below the ~35k
      tokens of that prompt, so the logged usage is incomplete, most
      likely because the bridge closes a tool-less session before its
      usage event arrives [INFERRED]. Next: wait for the usage event
      before closing (or log late events), then compare with the billing
      page. The $1.45 in STATUS is not reliable until then.
- [ ] **Auto mode classifier cost on GPT.** With `-BridgeSmallModel sol`
      each check logged 30,781 uncached input tokens (~$0.06) and no cache
      read. Check whether that is real (Copilot's billing page for the
      day) or the bridge's known-bad usage for one-shot calls. Only matters
      if the small model is GPT; the default (sonnet) is unaffected.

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
