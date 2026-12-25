from pathlib import Path
from typing import Any

import pytest

from deskhand.llm import ToolCall, Turn
from deskhand.models import NewRequest
from deskhand.store import Store

ROOT = Path(__file__).parent.parent


@pytest.fixture
def store(tmp_path: Path) -> Store:
    store = Store(tmp_path / "test.db")
    store.load_articles(ROOT / "knowledge")
    return store


@pytest.fixture
def request_(store: Store) -> Any:
    return store.add(NewRequest(sender="a@lakeside.example", subject="Badge", body="I lost my badge."))


def draft(**changes: Any) -> dict[str, Any]:
    return {
        "summary": "Lost badge",
        "team": "accounts",
        "priority": "high",
        "reply": "Please report it at https://desk.lakeside.example/badge.",
        "sources": ["badge"],
        "duplicate_of": None,
        "handover": False,
        "handover_reason": None,
        **changes,
    }


class Script:
    """A model that plays back fixed turns and remembers what it was sent."""

    name = "script"

    def __init__(self, *turns: list[tuple[str, dict[str, Any]]]) -> None:
        self.turns = list(turns)
        self.messages: list[Any] = []

    def next(self, system: str, tools: list[Any], messages: list[Any]) -> Turn:
        self.messages = messages
        calls = [ToolCall(f"c{len(messages)}-{i}", n, a) for i, (n, a) in enumerate(self.turns.pop(0))]
        content = [{"type": "tool_use", "id": c.id, "name": c.name, "input": c.input} for c in calls]
        return Turn(content or [{"type": "text", "text": "Hm."}], calls, input_tokens=10, output_tokens=5)

    def results(self) -> list[Any]:
        return [
            b
            for m in self.messages
            if isinstance(m["content"], list)
            for b in m["content"]
            if b["type"] == "tool_result"
        ]


SEARCH = ("search_knowledge", {"query": "lost badge"})
