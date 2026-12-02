# TODO

Next steps, in order. What is true today is in `STATUS.md`; what failed is
in `TODONT.md`.

1. An hour of real interactive work through `claude-copilot.ps1`. Watch the
   bridge log for `fresh-flattened` and `resuming although`, and note the
   AI credits used.
2. Work through "Open from that review" in `STATUS.md`. The cheapest first:
   skip busy conversations in `find_conversation`.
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
6. Explore and Plan subagents run on the main model. On a `-p` run with
   gpt-6-luna as the main model, the Explore subagent's session was
   `model=gpt-6-luna (asked gpt-6-luna)` [OBSERVED 2026-12-02, log
   bridge-2026-12-02-144519-8790]. They declare `model: "inherit"`, so on
   Opus every Explore pass is paid at Opus rates. Environment variables do
   not move them (TODONT). The bridge can: their requests carry
   `cc_is_subagent=true` in Claude Code's billing block (first system
   block), and the next system block opens with a fixed identity line,
   "You are a software architect and planning specialist for Claude Code"
   for Plan [OBSERVED 2026-12-02, dumps, Claude Code 2.1.334]; magpie has
   "You are a file search specialist for Claude Code" for Explore (not
   seen here yet). Plan: a `--subagent-model` that `pick_model` uses when
   both markers are present, so custom agents keep their own model lines;
   if Claude Code changes the strings it falls back to today's behaviour.
   Log the remap. The `pick_model` docstring ("subagents use
   claude-sonnet-5-5") is wrong for these two.
7. Small model: Copilot now offers `claude-haiku-5.5` [OBSERVED
   2026-12-02]. Haiku-class calls (titles, summaries) still go to
   `claude-sonnet-5.5`. Moving them to Haiku is cheaper; check the price
   and run a session before switching.
8. Blog post, then dev.to. Say plainly that GitHub's terms neither allow
   nor forbid this; OpenCode has a formal partnership, this has none.
   Screenshots: TUI mid-session with a tool call, the bridge log with
   fresh/resume/continue, the installer in Windows Sandbox. Crop the
   Copilot login name.
