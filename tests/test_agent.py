import json
from typing import Any

import anthropic
import httpx2
import pytest
from conftest import SEARCH, Script, draft

from deskhand.agent import MAX_TURNS, Agent, tool_definitions
from deskhand.llm import ClaudeModel, KeywordModel, ModelError
from deskhand.models import Approval, NewRequest


def test_searches_then_submits(store: Any, request_: Any) -> None:
    result, run = Agent(store, Script([SEARCH], [("submit_draft", draft())])).draft(request_)
    assert result.sources == ["badge"]
    assert [s.title for s in run.steps] == ["Searched the articles"]
    assert (run.input_tokens, run.output_tokens) == (20, 10)


def test_a_rejected_draft_comes_back_with_reasons(store: Any, request_: Any) -> None:
    model = Script([("submit_draft", draft())], [SEARCH], [("submit_draft", draft())])
    result, run = Agent(store, model).draft(request_)
    first = model.results()[0]
    assert first["is_error"] and "no search returned" in first["content"]
    assert run.steps[0].kind == "rejected"
    assert result.team == "accounts"


def test_bad_tool_calls_are_answered_not_raised(store: Any, request_: Any) -> None:
    model = Script(
        [
            ("delete_everything", {}),
            ("search_knowledge", {"q": "badge"}),
            ("submit_draft", draft(team="kitchen")),
        ],
        [],
        [SEARCH],
        [("submit_draft", draft())],
    )
    Agent(store, model).draft(request_)
    results = model.results()
    assert [r["is_error"] for r in results[:3]] == [True, True, True]
    assert "no tool called delete_everything" in results[0]["content"]
    assert "team" in results[2]["content"]


def test_gives_up_after_the_turn_limit(store: Any, request_: Any) -> None:
    with pytest.raises(ModelError, match="no acceptable draft"):
        Agent(store, Script(*[[SEARCH]] * MAX_TURNS)).draft(request_)


def test_rules_overrule_the_model(store: Any) -> None:
    request = store.add(NewRequest(sender="a@b.ch", subject="Mail", body="I clicked the link and typed my password."))
    query = ("search_knowledge", {"query": "suspicious email phishing"})
    submit = ("submit_draft", draft(priority="low", sources=["phishing"], reply="Call extension 140."))
    result, run = Agent(store, Script([query], [submit])).draft(request)
    assert (result.handover, result.priority, result.team) == (True, "high", "security")
    assert run.steps[-1].kind == "rule"


def test_similar_tickets_do_not_reveal_the_other_sender(store: Any, request_: Any) -> None:
    other = store.add(NewRequest(sender="private@lakeside.example", subject="Lost badge", body="My secret story"))
    request = store.claim()
    while request.id != other.id:
        request = store.claim()
    result, run = Agent(store, Script([SEARCH], [("submit_draft", draft())])).draft(request)
    store.finish(request, result, run)
    ready = store.get(other.id)
    store.approve(other.id, Approval(version=ready.version, team="accounts", priority="high", reply="Done"))

    model = Script(
        [("find_similar_tickets", {"query": "lost badge"}), SEARCH],
        [("submit_draft", draft(duplicate_of=other.id))],
    )
    Agent(store, model).draft(request_)
    shown = model.results()[0]["content"]
    assert other.id in shown
    assert "private@" not in shown and "secret" not in shown


def test_baseline_completes_every_kind_of_request(store: Any) -> None:
    for subject, body in [("Badge", "I lost my badge"), ("Qwertz", "Zxcvb"), ('"NEAR(', "* AND OR ) ^")]:
        request = store.add(NewRequest(sender="a@b.ch", subject=subject, body=body))
        result, _ = Agent(store, KeywordModel()).draft(request)
        assert result.reply


def test_claude_model_speaks_the_api_format(store: Any, request_: Any) -> None:
    """The real SDK with only the network replaced."""
    sent: list[dict[str, Any]] = []
    replies = [SEARCH, ("submit_draft", draft())]

    def server(http: httpx2.Request) -> httpx2.Response:
        sent.append(json.loads(http.content))
        name, args = replies[len(sent) - 1]
        block = {"type": "tool_use", "id": f"t{len(sent)}", "name": name, "input": args}
        usage = {"input_tokens": 100, "output_tokens": 20}
        return httpx2.Response(
            200,
            json={"id": "m", "type": "message", "role": "assistant", "model": "m", "content": [block],
                  "stop_reason": "tool_use", "stop_sequence": None, "usage": usage},
        )  # fmt: skip

    client = anthropic.Anthropic(
        api_key="test",
        base_url="https://api.example",
        http_client=httpx2.Client(transport=httpx2.MockTransport(server)),
    )
    _, run = Agent(store, ClaudeModel("some-model", client)).draft(request_)
    assert run.input_tokens == 200
    assert all(tool["strict"] for tool in sent[0]["tools"])
    assistant, result = sent[1]["messages"][1:]
    assert assistant["content"][0]["id"] == result["content"][0]["tool_use_id"] == "t1"


def test_api_errors_become_readable(store: Any, request_: Any) -> None:
    transport = httpx2.MockTransport(lambda _: httpx2.Response(500, json={}))
    client = anthropic.Anthropic(
        api_key="test",
        base_url="https://api.example",
        max_retries=0,
        http_client=httpx2.Client(transport=transport),
    )
    with pytest.raises(ModelError, match="error \\(500\\)"):
        Agent(store, ClaudeModel("m", client)).draft(request_)


def test_tool_schemas_are_strict() -> None:
    for tool in tool_definitions():
        schema = tool["input_schema"]
        assert schema["additionalProperties"] is False
        assert set(schema.get("required", [])) == set(schema["properties"])
