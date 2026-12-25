from typing import Any

import pytest
from conftest import draft

from deskhand.models import Article, Draft, NewRequest
from deskhand.policy import apply_rules, find_problems

BADGE = Article(
    id="badge",
    title="Badge",
    team="accounts",
    text="Report it at https://desk.lakeside.example/badge or a@b.ch.",
)


def problems(**changes: Any) -> str:
    return " ".join(find_problems(Draft(**draft(**changes)), {"badge": BADGE}, {"R-1"}))


def test_a_good_draft_passes() -> None:
    assert problems() == ""
    assert problems(duplicate_of="R-1", reply="Write to a@b.ch.") == ""


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"reply": "Go to https://desk.lakeside.example.evil.test/badge."}, "evil.test"),
        ({"reply": "Go to www.evil.test"}, "evil.test"),
        ({"reply": "Write to boss@evil.test"}, "boss@evil.test"),
        ({"reply": "Please reply with your current password."}, "asks for a password"),
        ({"reply": " "}, "empty"),
        ({"sources": ["badge", "made-up"]}, "made-up"),
        ({"sources": [], "reply": "Hi"}, "no source"),
        ({"duplicate_of": "R-9"}, "R-9"),
        ({"handover": True}, "Say why"),
    ],
)
def test_problems(changes: dict[str, Any], message: str) -> None:
    assert message in problems(**changes)


def test_warning_about_passwords_is_allowed() -> None:
    assert problems(reply="Never send your password to anyone.") == ""


@pytest.mark.parametrize(
    "body",
    [
        "I typed in my password on a strange page",
        "I clicked on the link in the mail",
        "Someone else is using my account",
        "They threaten me in a chat",
        "I am being bullied",
    ],
)
def test_sensitive_requests_always_reach_a_person(body: str) -> None:
    result, reasons = apply_rules(NewRequest(sender="a@b.ch", subject="Hi", body=body), Draft(**draft(priority="low")))
    assert result.handover and result.priority == "high" and reasons


def test_rules_never_lower_a_priority() -> None:
    result, _ = apply_rules(
        NewRequest(sender="a@b.ch", subject="phishing", body="x"), Draft(**draft(priority="urgent"))
    )
    assert result.priority == "urgent"


@pytest.mark.parametrize("body", ["I forgot my password", "The projector is broken", "Where is the link to the form?"])
def test_ordinary_requests_are_left_alone(body: str) -> None:
    original = Draft(**draft())
    assert apply_rules(NewRequest(sender="a@b.ch", subject="Hi", body=body), original) == (original, [])
