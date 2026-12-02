# TODO

Next steps, in order. What is true today is in `STATUS.md`; what failed is
in `TODONT.md`.

## For 2026-12-03

Where we left off: family names (`opus`, `sonnet`, `sol`, ...) and the
Explore/Plan switch to `-BridgeSubagentModel` landed in `ce9444a`, verified
headless on one Explore run. Each item below is small; the first one covers
the most.

- [ ] **Interactive session with the new defaults** (this is item 1 below,
      now with more to watch). `.\claude-copilot.ps1` in a real project, an
      hour. Get a Plan subagent to run at least once (plan mode, or ask for
      one): Plan has not been through the switch yet. In the log, grep
      `subagent asked for` (Explore/Plan moved), `fresh-flattened`,
      `resuming although`. Note the AI credits used.
- [ ] **Pairing verdicts for the new models.** `logs/tool-order/state.json`
      is from 2026-11-11 and has none for claude-sonnet-5.5,
      claude-haiku-5.5, gpt-6.2-sol, gpt-6.1-terra or gpt-6.2-astra; they get
      in on the `claude-`/`gpt-` prefixes only. `uv run check_tool_order.py`
      (~20 min, a few credits). It also gives claude-sonnet-5.5 its first
      run as the control.
- [ ] **Latest SDK?** The pin is 1.0.30 since 2026-11-10. Look at PyPI
      `github-copilot-sdk`. If newer: per CLAUDE.md, check the private
      imports (`copilot._mode`, `copilot._cli_version`), rerun the pairing
      check on it, then a `-p` run with tools.
- [ ] **Sol as main model, against Opus.** You say gpt-6.2-sol uses far
      fewer tokens at comparable quality. Measure it: the same small task
      twice, `-BridgeModel sol` and the default `opus`, and compare credits
      and log `cache_read`. If it holds, consider `sol` as the default and
      put the numbers in README's cost section.
- [ ] **Haiku as small model** (item 6 below): `-BridgeSmallModel haiku` for
      the same session; check titles and summaries still look right.
- [ ] **Auto mode on Sol** (item 4 below): one headless run with
      `-BridgeModel sol` and a Bash call the classifier judges. The
      classifier asks for `claude-sonnet-5`, so it still runs on Sonnet;
      check that this stays true and nothing gets blocked.
- [ ] Small: `pick_model` logs "has no same-version model on Copilot" on
      every classifier call (Claude Code asks for `claude-sonnet-5`). Log
      it once per requested id.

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
4. Auto mode on a GPT model. The client-side classifier's first stage asks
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
6. Small model: Copilot now offers `claude-haiku-5.5` [OBSERVED
   2026-12-02]. Haiku-class calls (titles, summaries) still go to
   `claude-sonnet-5.5`. Moving them to Haiku is cheaper; check the price
   and run a session before switching. It is now one word:
   `-BridgeSmallModel haiku`.
7. Blog post, then dev.to. Say plainly that GitHub's terms neither allow
   nor forbid this; OpenCode has a formal partnership, this has none.
   Screenshots: TUI mid-session with a tool call, the bridge log with
   fresh/resume/continue, the installer in Windows Sandbox. Crop the
   Copilot login name.
