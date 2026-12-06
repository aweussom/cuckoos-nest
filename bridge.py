"""bridge.py: Anthropic Messages API in front of GitHub Copilot SDK sessions,
so Claude Code can run on Copilot models. Normally started per session by
claude-copilot.ps1; by hand:

    BRIDGE_TOKEN=<random> .venv/Scripts/python.exe bridge.py --port 8790
    ANTHROPIC_BASE_URL=http://127.0.0.1:8790 ANTHROPIC_AUTH_TOKEN=<same> \
    ANTHROPIC_MODEL=claude-opus-5.5 claude

How it works, and why it is not a plain proxy:
  Copilot gives no raw completions; the SDK gives an agent session. But a
  session can (a) replace the system prompt, (b) allow ONLY client-declared
  tools, and (c) leave a declared tool without a handler. The runtime then
  emits external_tool.requested and PARKS the turn until someone answers with
  tools.handle_pending_tool_call. That is the bridge:

    POST /v1/messages (new user text)  -> session.send(text)
      model asks for tools              -> return tool_use, stop_reason=tool_use,
                                           turn stays parked in the session
    POST /v1/messages (tool_results)   -> handle_pending_tool_call per id,
                                           stream what the model does next

  Claude Code is stateless (full history every call); the session is not.
  Each call is matched to a live conversation by a signature of the message
  list. A call that matches nothing (first call, compaction, rewind, side
  calls like title generation) gets a fresh session seeded with the earlier
  history flattened to text. That path is lossy and logged as such.

Started life in agentry (github.com/aweussom/agentry), whose backends take one
user message in and give text out. This one is tool calls in both
directions, loopback only and one process per session, so it moved out.
Background and measurements: docs/FEASIBILITY-2026-11-09.md.
"""
import argparse
import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import queue
import re
import sys
import threading
import time
import uuid
from pathlib import Path

from flask import Flask, Response, jsonify, request

logging.basicConfig(format="%(asctime)s %(levelname)s %(filename)s:%(lineno)d %(funcName)s — %(message)s",
                    level=logging.INFO)
log = logging.getLogger("bridge")

from copilot import CopilotClient
from copilot.tools import Tool
from copilot._mode import ToolSet
from copilot.generated.rpc import (
    HandlePendingToolCallRequest, ExternalToolTextResultForLlm,
    ExternalToolTextResultForLlmBinaryResultsForLlm,
    ExternalToolTextResultForLlmBinaryResultsForLlmType, ModelsListRequest,
)
from copilot.generated.session_events import (
    ExternalToolRequestedData, AssistantMessageData, AssistantMessageDeltaData,
    SessionIdleData, SessionErrorData, AssistantUsageData,
)

app = Flask(__name__)

# Set in main().
LOOP = None
CLIENT = None
DEFAULT_MODEL = None
SMALL_MODEL = None
COPILOT_MODELS = set()
PARK_TIMEOUT_S = 1800      # a parked turn nobody resumes is aborted after this
TURN_TIMEOUT_S = 600       # max silence from the runtime while streaming

DUMP_DIR = os.environ.get("BRIDGE_DUMP_DIR")
# Shared secret with the client, one per run. Loopback keeps the LAN out but
# not other local processes, nor a browser page posting text/plain to
# 127.0.0.1, which needs no CORS preflight (REVIEW.md, 2026-11-10).
TOKEN = os.environ.get("BRIDGE_TOKEN", "")
CONVERSATIONS = {}         # conv_id -> Conversation
CONV_LOCK = threading.Lock()


def run_async(coro, timeout=120):
    """Run a coroutine on the SDK loop thread from a Flask worker."""
    return asyncio.run_coroutine_threadsafe(coro, LOOP).result(timeout=timeout)


# ---------------------------------------------------------------- signatures

def block_text(block):
    if isinstance(block, str):
        return block
    if block.get("type") == "text":
        return block.get("text", "")
    return ""


def message_signature(msg, user_text=True):
    """Stable fingerprint of one message. Ignores cache_control, thinking
    blocks and whitespace: Claude Code moves cache markers between calls and
    may trim text it echoes back. user_text=False leaves out the text of user
    messages: Claude Code rewrites context it already sent (after /model it
    re-wrapped the environment block in <system-reminder> tags, 2026-11-10)."""
    parts = [msg["role"]]
    content = msg["content"]
    if isinstance(content, str):
        content = [{"type": "text", "text": content}]
    for b in content:
        t = b.get("type")
        if t == "text":
            if msg["role"] == "user" and not user_text:
                continue
            txt = b.get("text", "").strip()
            if txt:
                parts.append("t:" + hashlib.sha1(txt.encode()).hexdigest()[:12])
        elif t == "tool_use":
            parts.append("u:" + b["id"])
        elif t == "tool_result":
            parts.append("r:" + b["tool_use_id"])
        elif t == "image":
            parts.append("i")
    return "|".join(parts)


def system_text(system):
    if system is None:
        return ""
    if isinstance(system, str):
        return system
    return "\n\n".join(block_text(b) for b in system)


# A metadata line: a header name, then only key=value; pairs. Claude Code's
# first system block is one: "x-anthropic-billing-header: cc_version=...;
# cc_entrypoint=...;". Matched by shape, not by name, so a renamed header or
# new keys are still caught; no instruction text has this shape.
METADATA_LINE = re.compile(r"^[A-Za-z0-9-]+:(?:\s*[A-Za-z0-9_]+=[^;\n]*;)+\s*$")
METADATA_LOGGED = set()


def copilot_system(system):
    """The system prompt as the Copilot session gets it: without metadata
    lines. A system prompt that starts with Claude Code's billing-header
    line never reached a Claude model; it saw no system prompt at all and
    none of it was billed (CLI 1.0.112, 2026-12-03, STATUS.md). The line
    also changes between requests, so it would spoil the prompt cache
    anywhere. The full text stays on the Conversation for matching and for
    inheriting_subagent."""
    kept = []
    for line in system.split("\n"):
        if not METADATA_LINE.match(line):
            kept.append(line)
            continue
        name = line.split(":", 1)[0]
        if name not in METADATA_LOGGED:
            METADATA_LOGGED.add(name)
            log.info("leaving metadata line '%s: ...' out of Copilot system prompts", name)
    return "\n".join(kept).strip()


# A system prompt that never reached the model shows in the bill: on
# 2026-12-03 a 141,298-character prompt was billed as 3,437 input tokens in
# all, the same as with an 80-character one. English and code run 3 to 4
# characters a token; under one token per CHARS_PER_TOKEN_FLOOR characters
# of system prompt alone, it was not there. Short prompts are not checked:
# the margin would be lost in the messages and tools.
CHARS_PER_TOKEN_FLOOR = 10
SYSTEM_CHECK_MIN_CHARS = 4000


def system_prompt_missing(sent_chars, billed_input_tokens):
    """True when Copilot billed fewer input tokens than the system prompt
    alone must cost, i.e. the model did not get it."""
    if sent_chars < SYSTEM_CHECK_MIN_CHARS:
        return False
    return billed_input_tokens < sent_chars / CHARS_PER_TOKEN_FLOOR


def tool_names(tools):
    return sorted(t["name"] for t in tools or [])


def declared_tools(tools):
    """Anthropic tool definitions as Copilot tools the SDK never answers."""
    sdk_tools = []
    for t in tools or []:
        sdk_tools.append(Tool(
            name=t["name"],
            description=t.get("description", ""),
            parameters=t.get("input_schema") or {"type": "object", "properties": {}},
            handler=None,           # never answered by the SDK: we answer it
            skip_permission=True,   # Claude Code does its own permission prompts
        ))
    return sdk_tools


# ---------------------------------------------------------------- conversation

NORMAL_FINISH_REASONS = {"stop", "tool_calls", "tool_use", "end_turn", None}


class Conversation:
    """One Copilot session standing in for one Claude Code conversation."""

    def __init__(self, model, system, tools):
        self.id = "conv_" + uuid.uuid4().hex[:10]
        self.model = model
        self.system = system
        self.tool_names = tool_names(tools)
        self.sigs = []              # signatures of messages the session has seen
        self.loose_sigs = []        # the same without user text, see message_signature
        # The history as it was before the last `continue`, or None. Claude
        # Code sends side requests on the main history that never enter its
        # transcript; find_conversation uses this to take the next real
        # message anyway.
        self.before_continue_sigs = None
        self.before_continue_loose = None
        self.events = queue.Queue() # SDK loop thread -> Flask worker
        self.pending = {}           # tool_call_id -> request_id (parked calls)
        self.parked_at = None
        self.busy = threading.Lock()
        self.session = None
        self.closed = False

        # Everything but tools and model, so retool() can resume with the same.
        session_system = copilot_system(system or "")
        self.system_sent_chars = len(session_system)
        self.session_kwargs = dict(
            available_tools=ToolSet().add_custom("*"),
            system_message={"mode": "replace", "content": session_system or "You are a helpful assistant."},
            streaming=True,
            skip_custom_instructions=True,
            enable_skills=False,
        )
        sdk_tools = declared_tools(tools)
        log.info("%s: creating session model=%s tools=%d system=%d chars (%d sent), expecting ~0.5 s",
                 self.id, model, len(sdk_tools), len(system or ""), len(session_system))
        self.session = run_async(CLIENT.create_session(tools=sdk_tools, model=model, **self.session_kwargs))
        self.session.on(self._on_event)
        log.info("%s: session %s up", self.id, self.session.session_id)

    def retool(self, tools):
        """Claude Code adds tools mid-session (ToolSearch loads deferred ones).
        resume_session on the live session id swaps the tool list and keeps
        history, also while a turn is parked (probed 2026-11-10, SDK 1.0.8).
        The client then routes events to the new session object only."""
        new_names = tool_names(tools)
        added = sorted(set(new_names) - set(self.tool_names))
        removed = sorted(set(self.tool_names) - set(new_names))
        log.info("%s: tool list changed (added %s, removed %s); resume_session with %d tools, "
                 "expecting history kept", self.id, added, removed, len(new_names))
        session = run_async(CLIENT.resume_session(self.session.session_id, tools=declared_tools(tools),
                                                  model=self.model, **self.session_kwargs))
        session.on(self._on_event)
        self.session = session
        self.tool_names = new_names
        log.info("%s: session %s resumed with the new tool list", self.id, session.session_id)

    def switch_model(self, model):
        """/model in Claude Code. set_model keeps the session's history
        (probed 2026-11-10, SDK 1.0.8); a new session would flatten it."""
        log.info("%s: switching model %s -> %s on the live session, expecting history kept",
                 self.id, self.model, model)
        run_async(self.session.set_model(model))
        self.model = model

    def _on_event(self, ev):
        # Runs on the SDK loop thread. Hand everything to the worker.
        d = ev.data
        if isinstance(d, AssistantMessageDeltaData):
            if d.delta_content:
                self.events.put(("delta", d.delta_content))
        elif isinstance(d, AssistantMessageData):
            reqs = [(r.tool_call_id, r.name, r.arguments) for r in (d.tool_requests or [])]
            self.events.put(("message", (d.content or "", reqs)))
        elif isinstance(d, ExternalToolRequestedData):
            self.events.put(("tool_requested", (d.tool_call_id, d.request_id)))
        elif isinstance(d, AssistantUsageData):
            if d.finish_reason not in NORMAL_FINISH_REASONS or d.content_filter_triggered:
                # 6 of 113 classifier calls answered nothing on 2026-12-04;
                # content_filter is the suspect (TODO.md). Name it.
                log.warning("%s: model call finished with %r (content filter %r), %d output tokens",
                            self.id, d.finish_reason, d.content_filter_triggered, d.output_tokens or 0)
            self.events.put(("usage", (d.input_tokens or 0, d.output_tokens or 0,
                                       d.cache_read_tokens or 0, d.cache_write_tokens or 0)))
            # Copilot's own price for the call, in billionths of an AI credit.
            nano_aiu = d.copilot_usage.total_nano_aiu if d.copilot_usage else None
            self.events.put(("cost", nano_aiu or 0))
        elif isinstance(d, SessionErrorData):
            self.events.put(("error", d.message or "unknown session error"))
        elif isinstance(d, SessionIdleData):
            self.events.put(("idle", None))

    def close(self, why):
        if self.closed:
            return
        self.closed = True
        log.info("%s: closing session (%s)", self.id, why)
        try:
            run_async(self.session.abort(), timeout=15)
        except Exception as e:
            log.warning("%s: abort failed: %s", self.id, e)
        try:
            run_async(self.session.disconnect(), timeout=15)
        except Exception as e:
            log.warning("%s: disconnect failed: %s", self.id, e)


def find_conversation(model, system, tools, sigs, loose_sigs):
    """A live conversation whose seen messages are exactly this request's
    history minus the new last message. Second choice: the same history
    where only the text of earlier user messages changed (Claude Code
    rewrote context it had already sent). The session keeps the old text;
    losing a re-wrapped reminder beats flattening the whole conversation.

    Third choice: the request's history is what a conversation had before
    its last `continue`. Claude Code then never kept that exchange: three
    minutes after a turn it sent a request of its own on the main history,
    the bridge took it as `continue`, and the owner's next message was
    flattened, twice in one session (2026-11-10, TODONT.md). A one-step
    rewind looks the same from here. The Copilot session still holds the
    dropped exchange, so plan_request tells the model to disregard it.

    Returns (conv, dropped_last_exchange), or (None, False)."""
    # Model and tools are not part of the match: plan_request switches the
    # model and swaps the tool list on the conversation it gets back.
    want_tools = tool_names(tools)
    with CONV_LOCK:
        live = [c for c in CONVERSATIONS.values() if not c.closed and c.system == system]
    candidates = [c for c in live if len(c.sigs) == len(sigs) - 1]
    for conv in candidates:
        if conv.sigs != sigs[:-1]:
            continue
        if conv.busy.locked():
            log.warning("%s: request matches its exact history, but a turn is still running on it; "
                        "not resuming it", conv.id)
            continue
        return conv, False
    for conv in candidates:
        if conv.loose_sigs != loose_sigs[:-1]:
            continue
        if conv.busy.locked():
            log.warning("%s: request matches its loose history, but a turn is still running on it; "
                        "not resuming it", conv.id)
            continue
        changed = [i for i, (a, b) in enumerate(zip(conv.sigs, sigs[:-1])) if a != b]
        log.warning("%s: resuming although the text of earlier user message(s) %s changed; "
                    "the session keeps the text it saw first", conv.id, changed)
        return conv, False
    for conv in live:
        if conv.before_continue_sigs is None:
            continue
        same_history = conv.before_continue_sigs == sigs[:-1]
        same_structure = conv.before_continue_loose == loose_sigs[:-1]
        if not same_history and not same_structure:
            continue
        if conv.pending:
            log.warning("%s: request matches its history before the last `continue`, but it is "
                        "parked on tool calls; not resuming it", conv.id)
            continue
        if conv.busy.locked():
            log.warning("%s: request matches its history before the last `continue`, but a turn "
                        "is still running on it; not resuming it", conv.id)
            continue
        log.warning("%s: resuming from before its last `continue`: the request has %d earlier "
                    "message(s), the session saw %d. The last exchange was a side request or was "
                    "rewound; the model is told to disregard it%s",
                    conv.id, len(sigs) - 1, len(conv.sigs),
                    "" if same_history else " (earlier user text also changed)")
        return conv, True
    explain_no_match(model, system, want_tools, sigs)
    return None, False


def explain_no_match(model, system, want_tools, sigs):
    """Log why no live conversation took this request. A request that should
    have resumed but did not ends on the lossy path, so say which check failed
    and, for history, the first message whose signature differs."""
    with CONV_LOCK:
        live = [c for c in CONVERSATIONS.values() if not c.closed]
    if not live:
        return
    if len(sigs) <= 1:
        return  # a new conversation; nothing to match
    for conv in live:
        reasons = []
        if conv.system != system:
            first = next((i for i, (a, b) in enumerate(zip(conv.system, system)) if a != b),
                         min(len(conv.system), len(system)))
            reasons.append(f"system differs at char {first} ({len(conv.system)} vs {len(system)} chars)")
        expected = sigs[:-1]
        if conv.sigs != expected:
            first = next((i for i, (a, b) in enumerate(zip(conv.sigs, expected)) if a != b),
                         min(len(conv.sigs), len(expected)))
            had = conv.sigs[first] if first < len(conv.sigs) else "(none)"
            got = expected[first] if first < len(expected) else "(none)"
            reasons.append(f"history: seen {len(conv.sigs)}, request has {len(expected)} before the new one; "
                           f"first difference at message {first}: seen {had!r}, got {got!r}")
        log.warning("%s: not resuming it: %s", conv.id, "; ".join(reasons) or "pending/busy")


def reap_parked():
    """Abort parked turns nobody came back for (user quit, rewound, ...)."""
    now = time.monotonic()
    with CONV_LOCK:
        stale = [c for c in CONVERSATIONS.values()
                 if c.parked_at and now - c.parked_at > PARK_TIMEOUT_S]
    for c in stale:
        c.close(f"parked > {PARK_TIMEOUT_S}s")
        with CONV_LOCK:
            CONVERSATIONS.pop(c.id, None)


# ---------------------------------------------------------------- flattening

def flatten_history(messages):
    """Lossy fallback: earlier turns as plain text for a fresh session."""
    lines = []
    for m in messages:
        content = m["content"]
        if isinstance(content, str):
            content = [{"type": "text", "text": content}]
        for b in content:
            t = b.get("type")
            if t == "text" and b.get("text", "").strip():
                lines.append(f"[{m['role']}]: {b['text']}")
            elif t == "tool_use":
                lines.append(f"[assistant called tool {b['name']} with {json.dumps(b.get('input'))}]")
            elif t == "tool_result":
                c = b.get("content")
                txt = c if isinstance(c, str) else "\n".join(block_text(x) for x in c or [])
                lines.append(f"[tool result]: {txt[:20000]}")
    return "\n\n".join(lines)


def user_text(msg):
    content = msg["content"]
    if isinstance(content, str):
        return content
    return "\n\n".join(block_text(b) for b in content if b.get("type") == "text")


# ---------------------------------------------------------------- tool results

def tool_result_for_llm(block, extra_text):
    content = block.get("content")
    texts, images = [], []
    if isinstance(content, str):
        texts.append(content)
    for c in content if isinstance(content, list) else []:
        if c.get("type") == "text":
            texts.append(c.get("text", ""))
        elif c.get("type") == "image" and c.get("source", {}).get("type") == "base64":
            images.append(ExternalToolTextResultForLlmBinaryResultsForLlm(
                data=c["source"]["data"], mime_type=c["source"]["media_type"],
                type=ExternalToolTextResultForLlmBinaryResultsForLlmType.IMAGE))
    if extra_text:
        # Text Claude Code put beside the tool results (system reminders,
        # a user interjection). Copilot has nowhere else to put it.
        texts.append(extra_text)
    is_error = bool(block.get("is_error"))
    return ExternalToolTextResultForLlm(
        text_result_for_llm="\n".join(texts) or "(no output)",
        result_type="failure" if is_error else "success",
        error="\n".join(texts) if is_error else None,
        binary_results_for_llm=images or None,
    )


# ---------------------------------------------------------------- the turn

def run_turn(conv, start):
    """Generator of internal events for one Messages API response.
    `start` kicks the session (send text, or answer parked calls)."""
    with conv.busy:
        # Drop leftovers from an earlier response (e.g. trailing usage).
        while not conv.events.empty():
            conv.events.get_nowait()
        conv.parked_at = None
        # start() talks to the Copilot runtime (send, or answering parked
        # calls). Raised here, it cut a streamed response off after
        # message_start and left the conversation open in an unknown state,
        # possibly with some parked calls answered and some not (REVIEW.md).
        try:
            start()
        except Exception as e:
            log.exception("%s: handing the turn to the Copilot runtime failed", conv.id)
            yield ("error", f"handing the turn to the Copilot runtime failed: {type(e).__name__}: {e}")
            return
        tool_batch = None       # tool requests of the latest assistant message
        requested = {}          # tool_call_id -> request_id seen so far
        while True:
            try:
                kind, payload = conv.events.get(timeout=TURN_TIMEOUT_S)
            except queue.Empty:
                yield ("error", f"no event from Copilot runtime for {TURN_TIMEOUT_S}s")
                return
            if kind == "delta":
                yield ("text", payload)
            elif kind == "message":
                content, reqs = payload
                yield ("message_end", content)
                if reqs:
                    tool_batch = reqs
                    log.info("%s: model asked for %d tool(s): %s", conv.id, len(reqs),
                             ", ".join(n for _, n, _ in reqs))
            elif kind == "tool_requested":
                call_id, request_id = payload
                requested[call_id] = request_id
            elif kind in ("usage", "cost"):
                yield (kind, payload)
            elif kind == "error":
                yield ("error", payload)
                return
            elif kind == "idle":
                yield ("stop", "end_turn")
                return
            # Park once every tool of the batch has its pending request.
            if tool_batch and all(cid in requested for cid, _, _ in tool_batch):
                conv.pending = {cid: requested[cid] for cid, _, _ in tool_batch}
                conv.parked_at = time.monotonic()
                for cid, name, args in tool_batch:
                    yield ("tool_use", (cid, name, args))
                log.info("%s: parked on %d tool call(s), waiting for client results",
                         conv.id, len(tool_batch))
                yield ("stop", "tool_use")
                return


def normalize_messages(messages):
    """Claude Code (2.1.319) puts role=system messages inside the list, also
    as the very last message (environment block). Copilot has one system
    prompt per session, so fold them into the user turn as tagged text and
    merge consecutive same-role messages."""
    out = []
    for m in messages:
        role = m["role"]
        content = m["content"]
        if isinstance(content, str):
            content = [{"type": "text", "text": content}]
        if role == "system":
            text = "\n\n".join(block_text(b) for b in content)
            role = "user"
            content = [{"type": "text", "text": f"<system-message>\n{text}\n</system-message>"}]
        if out and out[-1]["role"] == role:
            out[-1] = {"role": role, "content": out[-1]["content"] + list(content)}
        else:
            out.append({"role": role, "content": list(content)})
    return out


# A family is a model line Copilot keeps renumbering: claude-<family>-<version>
# and gpt-<version>-<family>. Copilot dropped claude-sonnet-5 for
# claude-sonnet-5.5 [OBSERVED 2026-11-25] and every hard-coded id broke, so
# options and Claude Code's family names resolve to the newest of the family
# instead. Variants with a suffix (claude-opus-4.8-fast) are not the family.
CLAUDE_FAMILY_ID = re.compile(r"^claude-(?P<family>[a-z]+)-(?P<version>\d+(?:\.\d+)*)$")
GPT_FAMILY_ID = re.compile(r"^gpt-(?P<version>\d+(?:\.\d+)*)-(?P<family>[a-z]+)$")


def model_family(model_id):
    """(family, version tuple) for a family member, else None."""
    match = CLAUDE_FAMILY_ID.match(model_id) or GPT_FAMILY_ID.match(model_id)
    if match is None:
        return None
    version = tuple(int(part) for part in match.group("version").split("."))
    return match.group("family"), version


def newest_in_family(family, models):
    """The highest-numbered model of the family that the pairing allowlist
    lets in, or None."""
    members = []
    for model_id in models:
        parsed = model_family(model_id)
        if parsed is not None and parsed[0] == family:
            members.append((parsed[1], model_id))
    members.sort(reverse=True)
    for _version, model_id in members:
        reason = pairing_refusal(model_id)
        if reason is None:
            return model_id
        log.info("family %s: skipping %s, refused: %s", family, model_id, reason)
    return None


def resolve_model_option(name, value, models):
    """An option is an exact Copilot id or a family name (opus, sonnet, sol,
    ...). Returns the Copilot id; exits when there is none."""
    if value in models:
        return value
    newest = newest_in_family(value, models)
    if newest is None:
        raise SystemExit(f"{name} {value!r}: neither a model nor a family Copilot offers; "
                         f"have {sorted(models)}")
    log.info("%s %s resolves to %s, the newest of its family on this account", name, value, newest)
    return newest


# Requested ids whose mapping to the newest of a family has been logged.
MAPPED_LOGGED = set()


def anthropic_id_to_copilot(requested):
    """claude-opus-5-5 -> claude-opus-5.5, when Copilot has that exact one."""
    match = re.match(r"^(claude-[a-z]+)-(\d+)-(\d+)(?:-\d{8})?$", requested)
    if match is None:
        return None
    candidate = f"{match.group(1)}-{match.group(2)}.{match.group(3)}"
    if candidate in COPILOT_MODELS:
        return candidate
    return None


def pick_model(requested):
    """Claude Code asks for Anthropic ids. The same version on Copilot wins;
    otherwise the newest model of the family. Haiku-class calls go to the
    small model."""
    requested = requested or ""
    if requested in COPILOT_MODELS:
        return requested
    if "haiku" in requested:
        return SMALL_MODEL
    same_version = anthropic_id_to_copilot(requested)
    if same_version is not None:
        return same_version
    for family in ("opus", "sonnet"):
        if family not in requested:
            continue
        newest = newest_in_family(family, COPILOT_MODELS)
        if newest is not None:
            # Once per id: the classifier asks for claude-sonnet-5 on every
            # checked tool call, and the line repeated each time.
            if requested not in MAPPED_LOGGED:
                MAPPED_LOGGED.add(requested)
                log.info("%s has no same-version model on Copilot; using %s, the newest %s "
                         "(logged once)", requested, newest, family)
            return newest
    if not requested:
        log.info("no model in request, using default %s", DEFAULT_MODEL)
        return DEFAULT_MODEL
    # Refuse instead of falling back: a silent fallback had Claude Code's
    # status line say "Fable 5.1" while claude-opus-5.5 answered (2026-11-10).
    usable = sorted(m for m in COPILOT_MODELS if pairing_refusal(m) is None)
    raise ValueError(f"model {requested!r} has no Copilot equivalent on this bridge "
                     f"(usable here: {', '.join(usable)}). Pick another model with /model.")


# Claude Code's built-in Explore and Plan subagents declare model "inherit",
# so they run on the main model: on Opus, every search pass at Opus rates.
# CLAUDE_CODE_SUBAGENT_MODEL(_FORCE) does not move them through the bridge
# (TODONT.md, Claude Code 2.1.334). Their requests carry Claude Code's
# cc_is_subagent=true in the billing block and open with a fixed identity
# line [OBSERVED 2026-12-02, dumps; the Explore line is magpie's]. Both must
# match; custom agents keep the model they ask for. If Claude Code changes
# the strings, nothing matches and they inherit again, as before.
SUBAGENT_MODEL = None
SUBAGENT_MARKER = "cc_is_subagent=true"
INHERITING_SUBAGENTS = {
    "Explore": "You are a file search specialist for Claude Code",
    "Plan": "You are a software architect and planning specialist for Claude Code",
}


def inheriting_subagent(system):
    """'Explore' or 'Plan' when the system prompt is theirs, else None."""
    if SUBAGENT_MARKER not in system:
        return None
    for name, identity in INHERITING_SUBAGENTS.items():
        if identity in system:
            return name
    return None


# Auto mode's classifier asks for whatever fills Claude Code's Sonnet slot,
# which the launcher fills with the small model. Its cost and judgement
# depend on the model far more than any other side call [OBSERVED
# 2026-12-05/06, STATUS]: Sol 6.5 credits a check (GPT never reads the
# cache across its one-shot sessions), Sonnet 1.02, Haiku 0.07 and graded
# like Sonnet on 13 of 14 actions. So it goes to --checker-model whatever
# it asks for, and only to a claude- model. Recognised by no tools plus its
# identity line: 118 of 118 classifier requests in the dumps, none of 239
# others. If Claude Code changes the line, nothing matches and it goes back
# to the Sonnet slot; CHECKER_CANARY_CHARS catches that.
CHECKER_MODEL = None
CHECKER_IDENTITY = "You are a security monitor for autonomous AI coding agents"
CHECKER_PREFIX = "claude-"
# The classifier's system prompt is ~141,000 characters; no other tool-less
# call seen comes near it.
CHECKER_CANARY_CHARS = 50_000
CHECKER_LOGGED = set()


def is_checker_request(system, tools):
    """True for auto mode's classifier: no tools and its identity line."""
    return not tools and CHECKER_IDENTITY in system


def checker_canary(system, tools):
    """True for a large tool-less request that is not recognised as the
    classifier: most likely the identity line changed."""
    return not tools and len(system) >= CHECKER_CANARY_CHARS and CHECKER_IDENTITY not in system


# Model families whose parallel tool results pair by id in the Copilot
# runtime. On CLI 1.0.73 GPT models paired by answer order
# (docs/FEASIBILITY-2026-11-09.md); the bridge works around it, but a wrong
# pairing hands the model another file's contents with no error anywhere,
# so a family stays out until check_tool_order.py reports it ok on the
# pinned SDK. gpt- went in on 2026-11-10: gpt-6-luna and gpt-6-sol were ok
# on CLI 1.0.108 (STATUS.md). A downgrade of the SDK pin below CLI 1.0.108
# must take gpt- out again. BRIDGE_ALLOW_UNVERIFIED=1 lifts this.
#
# The prefixes are the fallback. A verdict from check_tool_order.py, measured
# on the Copilot CLI this bridge runs, comes first: see pairing_refusal().
VERIFIED_MODEL_PREFIXES = ("claude-", "gpt-")

# model -> "ok" | "broken" | "inconclusive", only verdicts measured on the
# CLI this SDK bundles. Filled once at startup by load_pairing_verdicts().
TOOL_ORDER_STATE = Path(__file__).parent / "logs" / "tool-order" / "state.json"
PAIRING_VERDICTS = {}


def load_pairing_verdicts():
    """Read what check_tool_order.py measured. A verdict from another CLI
    version says nothing about this one, so it is left out and the prefixes
    decide for that model."""
    global PAIRING_VERDICTS
    if not TOOL_ORDER_STATE.exists():
        log.info("no %s: the allowlist is the prefixes %s. check_tool_order.py measures every "
                 "model the account has", TOOL_ORDER_STATE, VERIFIED_MODEL_PREFIXES)
        return
    from copilot._cli_version import CLI_VERSION
    log.info("reading pairing verdicts from %s, keeping those measured on CLI %s",
             TOOL_ORDER_STATE, CLI_VERSION)
    state = json.loads(TOOL_ORDER_STATE.read_text(encoding="utf-8"))
    verdicts = {}
    left_out = []
    for model, entry in state.items():
        if not isinstance(entry, dict):
            # Written before 2026-11-11: a bare verdict, no CLI version on it.
            left_out.append(f"{model} (no CLI version)")
            continue
        if entry.get("cli") != CLI_VERSION:
            left_out.append(f"{model} (CLI {entry.get('cli')})")
            continue
        verdicts[model] = entry["verdict"]
    PAIRING_VERDICTS = verdicts
    log.info("pairing verdicts for CLI %s: %s; left out: %s", CLI_VERSION, verdicts, left_out or "none")


def pairing_refusal(model):
    """None when the model may be used, else why not."""
    verdict = PAIRING_VERDICTS.get(model)
    if verdict == "ok":
        return None
    if verdict == "broken":
        return ("check_tool_order.py measured it broken on this Copilot CLI: parallel tool "
                "results were swapped")
    # Not measured on this CLI, or inconclusive: the prefixes decide.
    if model.startswith(VERIFIED_MODEL_PREFIXES):
        return None
    return (f"its tool results are not verified to pair by id in the Copilot runtime "
            f"(no ok verdict from check_tool_order.py on this CLI, and not one of "
            f"{', '.join(VERIFIED_MODEL_PREFIXES)}*)")


def require_verified(model):
    reason = pairing_refusal(model)
    if reason is None:
        return
    if os.environ.get("BRIDGE_ALLOW_UNVERIFIED") == "1":
        log.warning("model %s would be refused (%s); allowed by BRIDGE_ALLOW_UNVERIFIED=1", model, reason)
        return
    raise ValueError(f"model {model!r} is refused: {reason}. Run check_tool_order.py, "
                     f"or set BRIDGE_ALLOW_UNVERIFIED=1")


# Sent ahead of the user's message when the Copilot session holds one exchange
# that Claude Code's transcript does not (find_conversation, third choice).
DROPPED_EXCHANGE_NOTE = (
    "<system-message>\nThe previous exchange in this session (the last user message before this "
    "one, and your reply to it) is not part of the conversation: it was a side request from the "
    "client, or the user took it back. Disregard it and do not refer to it.\n</system-message>\n\n")


def plan_request(body):
    """Decide which conversation serves this call and how to kick it.
    Returns (conv, start_fn, path_label)."""
    model = pick_model(body.get("model"))
    system = system_text(body.get("system"))
    subagent = inheriting_subagent(system)
    if subagent is not None and SUBAGENT_MODEL and model != SUBAGENT_MODEL:
        log.info("%s subagent asked for %s; sending it to %s (--subagent-model)", subagent, model, SUBAGENT_MODEL)
        model = SUBAGENT_MODEL
    tools = body.get("tools") or []
    if CHECKER_MODEL and is_checker_request(system, tools):
        if model != CHECKER_MODEL and model not in CHECKER_LOGGED:
            # Once per asked-for model: it comes on every checked tool call.
            CHECKER_LOGGED.add(model)
            log.info("auto mode classifier asked for %s; sending it to %s (--checker-model, logged once)",
                     model, CHECKER_MODEL)
        model = CHECKER_MODEL
    elif checker_canary(system, tools) and "canary" not in CHECKER_LOGGED:
        CHECKER_LOGGED.add("canary")
        log.warning("a tool-less request with %d characters of system prompt is not recognised as auto mode's "
                    "classifier; if it is one, Claude Code changed its identity line and the classifier now "
                    "runs on %s, not --checker-model. Check CHECKER_IDENTITY against a dump (logged once)",
                    len(system), model)
    require_verified(model)
    # Server tools (web_search_20250305 and kin) run on Anthropic's side.
    # Passed on as plain tools they came back as "0 searches" with no error
    # (2026-11-10), so refuse them where Claude Code shows the reason.
    server_tools = [t.get("type") for t in tools if t.get("type") not in (None, "custom")]
    if server_tools:
        raise ValueError(f"server tool(s) {server_tools} run on Anthropic's servers and are not available "
                         f"through the Copilot bridge (WebSearch does not work here)")
    messages = normalize_messages(body["messages"])
    sigs = [message_signature(m) for m in messages]
    loose_sigs = [message_signature(m, user_text=False) for m in messages]
    last = messages[-1]

    conv, dropped_last_exchange = find_conversation(model, system, tools, sigs, loose_sigs)
    if conv and conv.model != model:
        conv.switch_model(model)
    if conv and conv.tool_names != tool_names(tools):
        conv.retool(tools)

    if conv and conv.pending:
        content = last["content"] if isinstance(last["content"], list) else []
        results = {b["tool_use_id"]: b for b in content if b.get("type") == "tool_result"}
        extra = "\n\n".join(b.get("text", "") for b in content if b.get("type") == "text").strip()
        if set(results) == set(conv.pending):
            pending = conv.pending

            def start():
                first = True
                # ORDER MATTERS. `pending` is in the model's tool_requests
                # order, and answers go out one at a time in that order. On
                # GPT models the runtime pairs results with calls by answer
                # order, not by request id: answering in reverse swapped the
                # results 3 of 3 times on gpt-6-luna; claude-sonnet-5 was
                # unaffected (probe_tool_order.py, 2026-11-09).
                for call_id, request_id in pending.items():
                    res = tool_result_for_llm(results[call_id], extra if first else "")
                    first = False
                    run_async(conv.session.rpc.tools.handle_pending_tool_call(
                        HandlePendingToolCallRequest(request_id=request_id, result=res)), timeout=30)
                conv.pending = {}
            conv.sigs = sigs
            conv.loose_sigs = loose_sigs
            # Tool results mean Claude Code kept this turn: no way back past it.
            conv.before_continue_sigs = None
            conv.before_continue_loose = None
            return conv, start, "resume"
        log.warning("%s: parked on %s but call carries results for %s; abandoning it",
                    conv.id, sorted(conv.pending), sorted(results))
        conv.close("tool results did not match parked calls")
        conv = None

    if conv and not conv.pending:
        text = user_text(last)
        path = "continue"
        if dropped_last_exchange:
            text = DROPPED_EXCHANGE_NOTE + text
            path = "continue-dropped-last"
        # What Claude Code holds before this message. If the next request
        # shows the same history again, this one was a side request.
        conv.before_continue_sigs = sigs[:-1]
        conv.before_continue_loose = loose_sigs[:-1]
        conv.sigs = sigs
        conv.loose_sigs = loose_sigs

        def start():
            run_async(conv.session.send(text), timeout=30)
        return conv, start, path

    # Fresh session. Seed earlier history as text when there is any.
    if last["role"] != "user":
        raise ValueError(f"last message must be from the user, got {last['role']}: "
                         f"{json.dumps(last['content'])[:300]}")
    conv = Conversation(model, system, tools)
    with CONV_LOCK:
        CONVERSATIONS[conv.id] = conv
    history = messages[:-1]
    if any(b.get("type") == "tool_result" for b in (last["content"] if isinstance(last["content"], list) else [])):
        # Results for calls this bridge never parked: everything goes to text.
        history = messages
        prompt = "Continue from the conversation above."
    else:
        prompt = user_text(last)
    if history:
        prompt = ("<earlier_conversation>\n" + flatten_history(history)
                  + "\n</earlier_conversation>\n\n" + prompt)
    conv.sigs = sigs
    conv.loose_sigs = loose_sigs
    path = "fresh-flattened" if history else "fresh"

    def start():
        run_async(conv.session.send(prompt), timeout=30)
    return conv, start, path


# ---------------------------------------------------------------- HTTP

def sse(event, data):
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


@app.before_request
def require_token():
    """Claude Code sends ANTHROPIC_AUTH_TOKEN as a Bearer token, an API key
    as x-api-key. Either must equal BRIDGE_TOKEN."""
    sent = request.headers.get("x-api-key", "")
    bearer = request.headers.get("Authorization", "")
    if bearer.startswith("Bearer "):
        sent = bearer[len("Bearer "):]
    if sent and hmac.compare_digest(sent, TOKEN):
        return None
    log.warning("refused %s %s from %s: missing or wrong token", request.method, request.path,
                request.remote_addr)
    return jsonify({"type": "error", "error": {"type": "authentication_error",
                                               "message": "missing or wrong bridge token"}}), 401


@app.post("/v1/messages")
def messages_endpoint():
    reap_parked()
    body = request.get_json(force=True)
    dump_name = None
    if DUMP_DIR:
        # Feasibility debugging: the exact shape Claude Code sends. Contains
        # prompts and file contents; scratch only.
        dump_name = f"{time.strftime('%H%M%S')}-{uuid.uuid4().hex[:6]}"
        with open(os.path.join(DUMP_DIR, dump_name + ".json"), "w", encoding="utf-8") as f:
            json.dump(body, f, indent=1)
    stream = bool(body.get("stream"))
    t0 = time.monotonic()
    try:
        conv, start, path = plan_request(body)
    except Exception as e:
        log.exception("could not plan request")
        return jsonify({"type": "error", "error": {"type": "invalid_request_error", "message": str(e)}}), 400
    log.info("%s: %s, %d messages, %d tools, model=%s (asked %s), stream=%s",
             conv.id, path, len(body["messages"]), len(body.get("tools") or []),
             conv.model, body.get("model"), stream)
    msg_id = "msg_" + uuid.uuid4().hex[:24]

    def produce():
        """Internal events -> Anthropic content blocks. Also records the
        assistant message's signature so the next call matches."""
        text_parts, tool_uses = [], []
        usage = [0, 0, 0, 0]
        nano_aiu = 0
        stop = "end_turn"
        for kind, payload in run_turn(conv, start):
            if kind == "text":
                text_parts.append(payload)
                yield ("text", payload)
            elif kind == "message_end":
                # Text between tool rounds inside one Copilot turn would be
                # glued together; keep a paragraph break.
                if text_parts and not text_parts[-1].endswith("\n"):
                    text_parts.append("\n\n")
                    yield ("text", "\n\n")
            elif kind == "tool_use":
                tool_uses.append(payload)
                yield ("tool_use", payload)
            elif kind == "usage":
                for i, v in enumerate(payload):
                    usage[i] += v
                # Copilot's input count includes cached tokens, Anthropic's
                # does not; Claude Code adds them up for its context gauge.
                usage[0] = max(0, usage[0] - payload[2] - payload[3])
            elif kind == "cost":
                nano_aiu += payload
            elif kind == "error":
                log.error("%s: %s", conv.id, payload)
                yield ("text", f"\n[bridge error] {payload}")
                stop = "end_turn"
                conv.close("error")
                with CONV_LOCK:
                    CONVERSATIONS.pop(conv.id, None)
            elif kind == "stop":
                stop = payload
        assistant = {"role": "assistant",
                     "content": [{"type": "text", "text": "".join(text_parts)}]
                     + [{"type": "tool_use", "id": cid} for cid, _, _ in tool_uses]}
        conv.sigs = conv.sigs + [message_signature(assistant)]
        conv.loose_sigs = conv.loose_sigs + [message_signature(assistant, user_text=False)]
        log.info("%s: done %s in %.1fs, in=%d out=%d cache_read=%d cache_write=%d aiu=%.6f",
                 conv.id, stop, time.monotonic() - t0, usage[0], usage[1], usage[2], usage[3],
                 nano_aiu / 1e9)
        billed_input = usage[0] + usage[2] + usage[3]
        if path.startswith("fresh") and billed_input and system_prompt_missing(conv.system_sent_chars, billed_input):
            log.error("%s: system-prompt-missing: sent %d chars of system prompt, Copilot billed %d input "
                      "tokens in all; the model most likely never saw it. Check copilot_system() against "
                      "a dump of this request (STATUS 2026-12-03)",
                      conv.id, conv.system_sent_chars, billed_input)
        if not body.get("tools") and stop == "end_turn":
            # Side calls with no tools (auto mode's classifier, titles) are
            # one-shot. Left open, every classifier check kept a Copilot
            # session alive for the life of the bridge (2026-11-10).
            conv.close("one-shot request without tools")
            with CONV_LOCK:
                CONVERSATIONS.pop(conv.id, None)
        yield ("end", (stop, usage))

    if not stream:
        content, text, stop, usage = [], [], "end_turn", [0, 0, 0, 0]
        for kind, payload in produce():
            if kind == "text":
                text.append(payload)
            elif kind == "tool_use":
                cid, name, args = payload
                content.append({"type": "tool_use", "id": cid, "name": name, "input": args or {}})
            elif kind == "end":
                stop, usage = payload
        body_text = "".join(text).strip()
        # Copilot has no stop sequences, so cut afterwards. Auto mode's
        # classifier asks for <severity>N</severity> with "</severity>" as the
        # stop sequence; Anthropic returns the text before it.
        stop_sequence = None
        for seq in body.get("stop_sequences") or []:
            at = body_text.find(seq)
            if at < 0:
                continue
            if stop_sequence is None or at < body_text.find(stop_sequence):
                stop_sequence = seq
        if stop_sequence is not None:
            body_text = body_text[:body_text.find(stop_sequence)]
            stop = "stop_sequence"
            log.info("%s: cut the reply at stop sequence %r", conv.id, stop_sequence)
        if body_text:
            content.insert(0, {"type": "text", "text": body_text})
        reply = {"id": msg_id, "type": "message", "role": "assistant", "model": conv.model,
                 "content": content, "stop_reason": stop, "stop_sequence": stop_sequence,
                 "usage": {"input_tokens": usage[0], "output_tokens": usage[1],
                           "cache_read_input_tokens": usage[2],
                           "cache_creation_input_tokens": usage[3]}}
        if dump_name:
            # The reply as Claude Code gets it, next to the request; streamed
            # replies are not dumped.
            with open(os.path.join(DUMP_DIR, dump_name + ".reply.json"), "w", encoding="utf-8") as f:
                json.dump({"raw_text": "".join(text), "reply": reply}, f, indent=1)
        return jsonify(reply)

    if body.get("stop_sequences"):
        log.warning("%s: stop_sequences %r on a streamed request are not applied; only non-streamed "
                    "replies are cut", conv.id, body["stop_sequences"])

    def generate():
        yield sse("message_start", {"type": "message_start", "message": {
            "id": msg_id, "type": "message", "role": "assistant", "model": conv.model,
            "content": [], "stop_reason": None, "stop_sequence": None,
            "usage": {"input_tokens": 0, "output_tokens": 0}}})
        index = -1
        text_open = False
        try:
            for kind, payload in produce():
                if kind == "text":
                    if not text_open:
                        index += 1
                        text_open = True
                        yield sse("content_block_start", {"type": "content_block_start", "index": index,
                                                          "content_block": {"type": "text", "text": ""}})
                    yield sse("content_block_delta", {"type": "content_block_delta", "index": index,
                                                      "delta": {"type": "text_delta", "text": payload}})
                elif kind == "tool_use":
                    if text_open:
                        yield sse("content_block_stop", {"type": "content_block_stop", "index": index})
                        text_open = False
                    cid, name, args = payload
                    index += 1
                    yield sse("content_block_start", {"type": "content_block_start", "index": index,
                                                      "content_block": {"type": "tool_use", "id": cid,
                                                                        "name": name, "input": {}}})
                    yield sse("content_block_delta", {"type": "content_block_delta", "index": index,
                                                      "delta": {"type": "input_json_delta",
                                                                "partial_json": json.dumps(args or {})}})
                    yield sse("content_block_stop", {"type": "content_block_stop", "index": index})
                elif kind == "end":
                    stop, usage = payload
                    if text_open:
                        yield sse("content_block_stop", {"type": "content_block_stop", "index": index})
                    yield sse("message_delta", {"type": "message_delta",
                                                "delta": {"stop_reason": stop, "stop_sequence": None},
                                                "usage": {"input_tokens": usage[0], "output_tokens": usage[1],
                                                          "cache_read_input_tokens": usage[2],
                                                          "cache_creation_input_tokens": usage[3]}})
                    yield sse("message_stop", {"type": "message_stop"})
        except GeneratorExit:
            # Client went away mid-response (Esc in Claude Code).
            log.warning("%s: client disconnected mid-stream; aborting the turn", conv.id)
            conv.close("client disconnected")
            raise

    return Response(generate(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/v1/messages/count_tokens")
def count_tokens():
    # Rough estimate; Claude Code only uses it for display and compaction hints.
    body = request.get_json(force=True)
    n = len(json.dumps(body)) // 4
    return jsonify({"input_tokens": n})


@app.get("/bridge/models")
def bridge_models():
    """The Copilot ids the options resolved to; the launcher hands them to
    Claude Code, which cannot take a family name like "sol"."""
    return jsonify({"default": DEFAULT_MODEL, "small": SMALL_MODEL, "subagent": SUBAGENT_MODEL,
                    "checker": CHECKER_MODEL})


@app.get("/v1/models")
def models():
    return jsonify({"data": [{"id": m, "type": "model", "display_name": m} for m in sorted(COPILOT_MODELS)],
                    "has_more": False})


def relocate_runtime_for_store_python():
    """Keep the SDK's downloaded runtime out of %LOCALAPPDATA% on a Microsoft
    Store Python.

    Why: Store Pythons virtualize writes under AppData. The SDK caches its
    runtime at %LOCALAPPDATA%/github-copilot-sdk/..., the files land in the
    package's LocalCache instead, and the runtime then fails to load its
    native library ("LoadLibraryExW failed"). A directory next to this file
    is not virtualized. Copied from agentry's backends.py.
    In: nothing. Out: sets COPILOT_CLI_EXTRACT_DIR, or does nothing off
    Windows, on a regular Python, or when the caller already set it.
    """
    if sys.platform != "win32" or os.environ.get("COPILOT_CLI_EXTRACT_DIR"):
        return
    if "WindowsApps" not in sys.base_prefix:
        return
    try:
        from copilot._cli_version import CLI_VERSION
    except ImportError:
        return
    target = Path(__file__).parent / ".copilot-runtime" / (CLI_VERSION or "unpinned")
    os.environ["COPILOT_CLI_EXTRACT_DIR"] = str(target)
    log.info("Store Python detected; Copilot runtime dir -> %s", target)


def main():
    global LOOP, CLIENT, DEFAULT_MODEL, SMALL_MODEL, SUBAGENT_MODEL, CHECKER_MODEL, COPILOT_MODELS
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8790)
    ap.add_argument("--host", default="127.0.0.1",
                    help="loopback only: 127.0.0.1, ::1 or localhost")
    ap.add_argument("--model", default="sol",
                    help="a Copilot id, or a family (opus, sonnet, sol, ...) for its newest model")
    ap.add_argument("--small-model", default="sonnet",
                    help="for Claude Code's haiku-class calls (titles, summaries); id or family")
    ap.add_argument("--subagent-model", default="sonnet",
                    help="for the Explore and Plan subagents, which would inherit the main model; "
                         "id or family, empty to let them inherit")
    ap.add_argument("--checker-model", default="haiku",
                    help="for auto mode's classifier, whatever model it asks for; a claude- id or family")
    args = ap.parse_args()
    # This endpoint hands out tool calls that Claude Code executes on its own
    # machine. The token keeps out local callers that do not have it; the LAN
    # stays out because it never gets a socket. Loopback only.
    if args.host not in ("127.0.0.1", "::1", "localhost"):
        raise SystemExit(f"--host {args.host!r} refused: the harness bridge binds loopback only "
                         f"(127.0.0.1, ::1 or localhost)")
    if not TOKEN:
        raise SystemExit("BRIDGE_TOKEN is not set. The bridge refuses to run without a token: "
                         "set BRIDGE_TOKEN=<random> here and ANTHROPIC_AUTH_TOKEN=<same> for claude "
                         "(claude-copilot.ps1 does both)")
    load_pairing_verdicts()

    LOOP = asyncio.new_event_loop()
    threading.Thread(target=LOOP.run_forever, daemon=True, name="copilot-sdk-loop").start()
    relocate_runtime_for_store_python()
    CLIENT = CopilotClient()
    log.info("starting Copilot runtime, expecting it up within ~30 s")
    run_async(CLIENT.start(), timeout=600)
    ml = run_async(CLIENT.rpc.models.list(ModelsListRequest()), timeout=30)
    COPILOT_MODELS = {m.id for m in ml.models}
    # Resolved against the account's list, so a family name follows Copilot's
    # renumbering. Checked against the allowlist after resolving.
    DEFAULT_MODEL = resolve_model_option("--model", args.model, COPILOT_MODELS)
    SMALL_MODEL = resolve_model_option("--small-model", args.small_model, COPILOT_MODELS)
    if args.subagent_model:
        SUBAGENT_MODEL = resolve_model_option("--subagent-model", args.subagent_model, COPILOT_MODELS)
    CHECKER_MODEL = resolve_model_option("--checker-model", args.checker_model, COPILOT_MODELS)
    if not CHECKER_MODEL.startswith(CHECKER_PREFIX):
        raise SystemExit(f"--checker-model: {CHECKER_MODEL} refused. Auto mode's classifier runs only on "
                         f"{CHECKER_PREFIX}* models: on gpt-6.2-sol it cost 6.5 credits a check against "
                         f"0.07 on Haiku, because GPT never reads the cache across one-shot sessions "
                         f"(TODONT.md, 'Sol (or any GPT) as the small model')")
    for name, model in (("--model", DEFAULT_MODEL), ("--small-model", SMALL_MODEL),
                        ("--subagent-model", SUBAGENT_MODEL), ("--checker-model", CHECKER_MODEL)):
        if model is None:
            continue
        try:
            require_verified(model)
        except ValueError as e:
            raise SystemExit(f"{name}: {e}")
    log.info("bridge on http://%s:%d, default=%s small=%s subagent=%s checker=%s", args.host, args.port,
             DEFAULT_MODEL, SMALL_MODEL, SUBAGENT_MODEL or "(inherit)", CHECKER_MODEL)
    app.run(host=args.host, port=args.port, threaded=True)


if __name__ == "__main__":
    main()
