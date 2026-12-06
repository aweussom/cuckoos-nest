"""Offline test of model choice in bridge.py: family names resolved to the
newest model, Claude Code's ids mapped, and Explore/Plan moved to the
subagent model. No Copilot runtime.

    uv run python tests/test_models.py

Exits 0 when every check holds, 1 with the failing check named otherwise.
"""
import logging
import sys
from pathlib import Path

logging.basicConfig(format="%(asctime)s %(levelname)s %(filename)s:%(lineno)d %(funcName)s — %(message)s",
                    level=logging.INFO)
log = logging.getLogger("test-models")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import bridge  # noqa: E402

FAILED = []

# Copilot's list on 2026-12-02 plus older and variant ids, to check that the
# newest wins and suffixed variants are not family members.
MODELS = {"auto", "claude-haiku-5.5", "claude-opus-5", "claude-opus-5.5", "claude-opus-4.8-fast",
          "claude-sonnet-5.5", "gpt-5.3-codex", "gpt-6-luna", "gpt-6.1-terra", "gpt-6.2-astra",
          "gpt-6-sol", "gpt-6.2-sol", "kimi-k3"}

# Openings of real system prompts, Claude Code 2.1.334 [OBSERVED 2026-12-02, dumps].
BILLING_SUBAGENT = "x-anthropic-billing-header: cc_version=2.1.334.67d; cc_entrypoint=sdk-cli; cc_is_subagent=true;"
BILLING_MAIN = "x-anthropic-billing-header: cc_version=2.1.334.883; cc_entrypoint=sdk-cli;"
SDK_LINE = "You are a Claude agent, built on Anthropic's Claude Agent SDK."
PLAN_LINE = "You are a software architect and planning specialist for Claude Code. Your role is to explore t"
EXPLORE_LINE = "You are a file search specialist for Claude Code."
MAIN_LINE = "You are an agent working with the user toward their goals, using your own judgment along the way."


def check(name, got, want):
    if got == want:
        log.info("PASS %s", name)
        return
    log.error("FAIL %s: got %r, want %r", name, got, want)
    FAILED.append(name)


def system(*blocks):
    return bridge.system_text([{"type": "text", "text": b} for b in blocks])


def main():
    bridge.PAIRING_VERDICTS = {}
    bridge.COPILOT_MODELS = MODELS
    bridge.SMALL_MODEL = "claude-sonnet-5.5"

    log.info("families resolve to their newest member")
    check("1 opus", bridge.newest_in_family("opus", MODELS), "claude-opus-5.5")
    check("1 sonnet", bridge.newest_in_family("sonnet", MODELS), "claude-sonnet-5.5")
    check("1 sol", bridge.newest_in_family("sol", MODELS), "gpt-6.2-sol")
    check("1 luna", bridge.newest_in_family("luna", MODELS), "gpt-6-luna")
    check("1 fast variant is not opus", bridge.model_family("claude-opus-4.8-fast"), None)
    check("1 codex is a family too", bridge.newest_in_family("codex", MODELS), "gpt-5.3-codex")
    check("1 unknown family", bridge.newest_in_family("fable", MODELS), None)

    log.info("a broken verdict skips to the next newest")
    bridge.PAIRING_VERDICTS = {"gpt-6.2-sol": "broken"}
    check("2 sol without 6.2", bridge.newest_in_family("sol", MODELS), "gpt-6-sol")
    bridge.PAIRING_VERDICTS = {}

    log.info("options take an id or a family")
    check("3 exact id", bridge.resolve_model_option("--model", "claude-opus-5", MODELS), "claude-opus-5")
    check("3 family", bridge.resolve_model_option("--model", "sol", MODELS), "gpt-6.2-sol")
    try:
        bridge.resolve_model_option("--model", "fable", MODELS)
        check("3 unknown refused", "accepted", "SystemExit")
    except SystemExit:
        check("3 unknown refused", "SystemExit", "SystemExit")

    log.info("Claude Code's ids")
    check("4 same version", bridge.pick_model("claude-opus-5-5"), "claude-opus-5.5")
    check("4 older exact id kept", bridge.pick_model("claude-opus-5"), "claude-opus-5")
    check("4 sonnet-5 gone -> newest sonnet", bridge.pick_model("claude-sonnet-5"), "claude-sonnet-5.5")
    check("4 haiku -> small", bridge.pick_model("claude-haiku-5-5"), "claude-sonnet-5.5")
    check("4 copilot id as is", bridge.pick_model("gpt-6.2-sol"), "gpt-6.2-sol")

    log.info("Explore and Plan are recognised by both markers only")
    check("5 plan", bridge.inheriting_subagent(system(BILLING_SUBAGENT, SDK_LINE, PLAN_LINE)), "Plan")
    check("5 explore", bridge.inheriting_subagent(system(BILLING_SUBAGENT, SDK_LINE, EXPLORE_LINE)), "Explore")
    check("5 main session", bridge.inheriting_subagent(system(BILLING_MAIN, SDK_LINE, MAIN_LINE)), None)
    check("5 custom subagent", bridge.inheriting_subagent(system(BILLING_SUBAGENT, SDK_LINE, MAIN_LINE)), None)
    check("5 identity without marker", bridge.inheriting_subagent(system(BILLING_MAIN, SDK_LINE, PLAN_LINE)), None)

    log.info("the billing-header line is kept from the Copilot session, nothing else")
    full = system(BILLING_SUBAGENT, SDK_LINE, PLAN_LINE)
    check("6 header gone", bridge.copilot_system(full).startswith(SDK_LINE), True)
    check("6 rest kept", bridge.copilot_system(full).endswith(PLAN_LINE), True)
    check("6 no header unchanged", bridge.copilot_system(MAIN_LINE), MAIN_LINE)
    renamed = "x-claude-usage-header: cc_version=3.0.1.abc; cc_new_key=1;"
    check("6 renamed header gone", bridge.copilot_system(system(renamed, MAIN_LINE)), MAIN_LINE)
    prose = ["Note: keep it short; answer in one line.", "Rules: a=b; then continue as usual",
             "Example: `x=1;` sets x."]
    for line in prose:
        check(f"6 prose kept: {line[:20]}", bridge.copilot_system(line), line)

    log.info("a system prompt missing from the bill is flagged (numbers from 2026-12-03)")
    check("7 dropped classifier", bridge.system_prompt_missing(141298, 3437), True)
    check("7 arrived classifier", bridge.system_prompt_missing(141298, 47286 + 4), False)
    check("7 arrived main -p", bridge.system_prompt_missing(7107, 25004), False)
    check("7 short prompt unchecked", bridge.system_prompt_missing(80, 3), False)

    log.info("auto mode's classifier is recognised by no tools plus its identity line")
    checker_line = bridge.CHECKER_IDENTITY + ".\n\n## Context\n\n" + "rules " * 25_000
    classifier = system(BILLING_MAIN, checker_line)
    a_tool = [{"name": "Bash", "input_schema": {}}]
    check("8 classifier", bridge.is_checker_request(classifier, []), True)
    check("8 classifier with tools is not", bridge.is_checker_request(classifier, a_tool), False)
    check("8 main session", bridge.is_checker_request(system(BILLING_MAIN, SDK_LINE, MAIN_LINE), []), False)
    check("8 canary quiet on the classifier", bridge.checker_canary(classifier, []), False)
    changed = system(BILLING_MAIN, "You are a safety reviewer.\n" + "rules " * 25_000)
    check("8 canary on a changed identity", bridge.checker_canary(changed, []), True)
    check("8 canary quiet on a small side call", bridge.checker_canary(system(BILLING_MAIN, MAIN_LINE), []), False)
    check("8 canary quiet with tools", bridge.checker_canary(changed, a_tool), False)

    if FAILED:
        log.error("%d check(s) failed: %s", len(FAILED), ", ".join(FAILED))
        sys.exit(1)
    log.info("all checks passed")


if __name__ == "__main__":
    main()
