"""The models that can do the assistant's thinking: one on this computer, or Claude.

Both offer the same two calls. `next()` returns what the model says and which tools it
wants; `results()` hands back what those tools did.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import NamedTuple

from .profile import default_path
from .tools import TOOLS

URL = os.environ.get("AURA_ASSISTANT_URL", "http://127.0.0.1:11434")
CLAUDE = "claude-opus-5-6"


class Unavailable(Exception):
    pass


class Call(NamedTuple):
    id: str
    name: str
    arguments: object


class Result(NamedTuple):
    call: Call
    text: str
    failed: bool


def _call(path: str, body: dict | None = None, timeout: int = 600) -> dict:
    request = urllib.request.Request(
        URL + path,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        with error:
            raise Unavailable(f"The model reported an error: {error.read().decode(errors='replace')[:300]}") from error
    except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
        raise Unavailable(
            "The assistant is not running. Switch it on under Features, or run `aura enable assistant`."
        ) from error


def local_model() -> str:
    chosen = os.environ.get("AURA_MODEL")
    names = [m["name"] for m in _call("/api/tags", timeout=5).get("models", [])]
    if chosen in names:
        return chosen
    if not names:
        raise Unavailable("The assistant's model is still downloading. Try again in a few minutes.")
    return names[0]


class Local:
    """A model served by Ollama on this computer. Nothing it reads is sent anywhere."""

    steps = 15  # a small model that has not finished by then is going in circles

    def __init__(self, system: str, history: list[dict], goal: str):
        self.model = local_model()
        self.messages = [{"role": "system", "content": system}, *history, {"role": "user", "content": goal}]
        self.tools = [{"type": "function", "function": {
            "name": name, "description": tool.about, "parameters": tool.schema()}} for name, tool in TOOLS.items()]

    def next(self) -> tuple[str, list[Call]]:
        message = _call("/api/chat", {
            "model": self.model, "messages": self.messages, "tools": self.tools,
            "stream": False, "options": {"num_ctx": 8192},
        }).get("message", {})
        self.messages.append(message)
        calls = [Call(str(i), c.get("function", {}).get("name", ""), c.get("function", {}).get("arguments"))
                 for i, c in enumerate(message.get("tool_calls") or [])]
        return re.sub(r"<think>.*?</think>", "", message.get("content") or "", flags=re.S).strip(), calls

    def results(self, results: list[Result]) -> None:
        for r in results:  # its memory is short, so long pages are trimmed further
            self.messages.append({"role": "tool", "tool_name": r.call.name, "content": r.text[:6000]})


def key_path() -> Path:
    return default_path().with_name("claude.key")


def save_key(key: str) -> None:
    """Keep the key for your own Anthropic account, readable only by you."""
    key = key.strip()
    if not re.fullmatch(r"[\x21-\x7e]{20,300}", key):
        raise ValueError("That does not look like an API key.")
    path = key_path()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.unlink(missing_ok=True)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
        file.write(key)


def forget_key() -> None:
    key_path().unlink(missing_ok=True)


def _replayable(content: list) -> list:
    """If another model took over mid-answer, its predecessor's thoughts and calls must not be sent back."""
    kinds = [block.type for block in content]
    if "fallback" not in kinds:
        return content
    last = len(kinds) - 1 - kinds[::-1].index("fallback")
    return [b for i, b in enumerate(content)
            if i >= last or b.type not in ("thinking", "redacted_thinking", "tool_use")]


class Claude:
    """Claude, through your own Anthropic account. What the assistant reads is sent to Anthropic."""

    steps = 40

    def __init__(self, system: str, history: list[dict], goal: str):
        try:
            import anthropic
        except ImportError as error:
            raise Unavailable("Claude support is not installed on this system.") from error
        self.sdk = anthropic
        try:
            key = key_path().read_text().strip()
        except FileNotFoundError:
            key = None  # the SDK then looks for a sign-in made with `ant auth login`
        self.client = anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()
        self.system = system
        self.messages = [*history, {"role": "user", "content": goal}]
        self.tools = [{"name": name, "description": tool.about, "input_schema": tool.schema()}
                      for name, tool in TOOLS.items()]

    def next(self) -> tuple[str, list[Call]]:
        sdk = self.sdk
        try:
            reply = self.client.beta.messages.create(
                model=CLAUDE, max_tokens=16000, system=self.system, tools=self.tools, messages=self.messages,
                thinking={"type": "adaptive"}, output_config={"effort": "medium"},
                cache_control={"type": "ephemeral"},
                # If Claude's safety checks decline a request, another Claude model may answer it instead.
                betas=["server-side-fallback-2026-07-01"], fallbacks="default",
            )
        except (sdk.AuthenticationError, sdk.PermissionDeniedError) as error:
            raise Unavailable("Anthropic did not accept your key. Connect Claude again on the Assistant page.") from error
        except sdk.RateLimitError as error:
            raise Unavailable("Your Anthropic account has reached its limit for now. Try again later.") from error
        except sdk.APIStatusError as error:
            raise Unavailable(f"Claude could not answer: {error.message}") from error
        except sdk.APIConnectionError as error:
            raise Unavailable("Could not reach Claude. Are you online?") from error
        except (sdk.AnthropicError, TypeError) as error:
            if isinstance(error, TypeError) and "authentication" not in str(error):
                raise
            raise Unavailable("Claude is not connected. Add your key on the Assistant page.") from error
        if reply.stop_reason == "refusal":
            raise Unavailable("Claude declined this request.")
        if reply.stop_reason not in ("end_turn", "tool_use"):  # a cut-off reply can hold half a tool call
            raise Unavailable(f"Claude's answer was cut short ({reply.stop_reason}). Try a smaller request.")
        content = _replayable(reply.content)
        self.messages.append({"role": "assistant", "content": content})
        calls = [Call(b.id, b.name, b.input) for b in content if b.type == "tool_use"]
        return "\n".join(b.text for b in content if b.type == "text").strip(), calls

    def results(self, results: list[Result]) -> None:
        self.messages.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": r.call.id, "content": r.text, "is_error": r.failed} for r in results]})


BRAINS = {"local": Local, "claude": Claude}
