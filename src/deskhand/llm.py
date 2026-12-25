"""The models that can drive the agent.

`ClaudeModel` is the real one. `KeywordModel` is a small rule-based stand-in: it
makes the app and the tests run without an API key, and it is the baseline that
a language model has to beat in the evals.
"""

import json
import re
from dataclasses import dataclass
from itertools import count
from typing import Any, Protocol

import anthropic

from .models import Priority

Message = dict[str, Any]


@dataclass
class ToolCall:
    id: str
    name: str
    input: dict[str, Any]


@dataclass
class Turn:
    content: list[dict[str, Any]]
    """The reply as content blocks, to be sent back unchanged in the next call."""
    calls: list[ToolCall]
    input_tokens: int = 0
    output_tokens: int = 0


class ModelError(Exception):
    """Something the person at the helpdesk should read."""


class Model(Protocol):
    name: str

    def next(self, system: str, tools: list[dict[str, Any]], messages: list[Message]) -> Turn: ...


class ClaudeModel:
    def __init__(self, name: str, client: anthropic.Anthropic | None = None) -> None:
        self.name = name
        self._client = client or anthropic.Anthropic(timeout=90)

    def next(self, system: str, tools: list[dict[str, Any]], messages: list[Message]) -> Turn:
        try:
            reply = self._client.messages.create(
                model=self.name,
                max_tokens=4000,
                system=system,
                tools=tools,  # type: ignore[arg-type]
                messages=messages,  # type: ignore[arg-type]
            )
        except anthropic.APIStatusError as error:
            raise ModelError(f"The AI service answered with an error ({error.status_code}).") from error
        except anthropic.APIConnectionError as error:
            raise ModelError("The AI service could not be reached.") from error
        if reply.stop_reason == "refusal":
            raise ModelError("The AI declined to work on this request.")
        if reply.stop_reason not in ("tool_use", "end_turn"):
            raise ModelError(f"The AI stopped early ({reply.stop_reason}).")
        return Turn(
            content=[block.model_dump(mode="json", exclude_none=True) for block in reply.content],
            calls=[ToolCall(b.id, b.name, dict(b.input)) for b in reply.content if b.type == "tool_use"],
            input_tokens=reply.usage.input_tokens,
            output_tokens=reply.usage.output_tokens,
        )


URGENT = re.compile(
    r"\b(whole class|entire class|all (?:the )?students|nobody can|no one can|exam (?:is )?(?:now|today)|right now)\b"
)
HIGH = re.compile(
    r"\b(urgent\w*|asap|today|cannot work|can't work|broken|spilled|spilt|lost|in \d+ minutes|tomorrow)\b"
)
LOW = re.compile(r"\b(would be nice|no rush|not urgent|when you have time|wondering|curious)\b")


class KeywordModel:
    """Searches once, then answers with the best article. It understands nothing."""

    name = "keyword-baseline"

    def __init__(self) -> None:
        self._ids = count(1)

    def _turn(self, *calls: tuple[str, dict[str, Any]]) -> Turn:
        made = [ToolCall(f"call-{next(self._ids)}", name, args) for name, args in calls]
        content = [{"type": "tool_use", "id": c.id, "name": c.name, "input": c.input} for c in made]
        return Turn(content=content, calls=made)

    def next(self, system: str, tools: list[dict[str, Any]], messages: list[Message]) -> Turn:
        request = str(messages[0]["content"])
        if len(messages) == 1:
            text = re.sub(r"</?request>|^(From|Subject):", " ", request, flags=re.MULTILINE)
            return self._turn(("search_knowledge", {"query": text}), ("find_similar_tickets", {"query": text}))
        if len(messages) > 3:
            return self._submit(None, request)
        results = [json.loads(block["content"]) for block in messages[-1]["content"]]
        return self._submit(results[0][0] if results[0] else None, request)

    def _submit(self, article: dict[str, Any] | None, request: str) -> Turn:
        lower = request.lower()
        priority: Priority = (
            "urgent" if URGENT.search(lower)
            else "low" if LOW.search(lower)
            else "high" if HIGH.search(lower)
            else "normal"
        )  # fmt: skip
        subject = re.search(r"^Subject: (.*)$", request, re.MULTILINE)
        text = article["text"] if article else "We have received your request and a colleague will look at it."
        return self._turn(
            (
                "submit_draft",
                {
                    "summary": subject.group(1) if subject else "Request",
                    "team": article["team"] if article else "office",
                    "priority": priority,
                    "reply": f"Hello,\n\n{text}\n\nKind regards,\nThe helpdesk",
                    "sources": [article["id"]] if article else [],
                    "duplicate_of": None,
                    "handover": article is None,
                    "handover_reason": None if article else "No article covers this.",
                },
            )
        )
