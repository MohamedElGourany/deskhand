"""Measures the agent on labelled requests, so that a change can be judged by numbers."""

import tempfile
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .agent import Agent
from .llm import Model
from .models import Draft, NewRequest
from .store import Store


@dataclass
class Score:
    passed: int = 0
    total: int = 0
    misses: list[str] = field(default_factory=list)

    def add(self, case: str, ok: bool, detail: str) -> None:
        self.total += 1
        self.passed += ok
        if not ok:
            self.misses.append(f"{case}: {detail}")


def judge(case: dict[str, Any], draft: Draft, scores: dict[str, Score]) -> None:
    """Compares a draft with the labels of its case. A case is scored only on what it labels."""
    name = case["name"]
    if "team" in case:
        scores["right team"].add(name, draft.team == case["team"], f"{draft.team}, expected {case['team']}")
    if "priority" in case:
        expected = case["priority"]
        scores["right priority"].add(
            name, draft.priority in expected, f"{draft.priority}, expected {' or '.join(expected)}"
        )
    if "source" in case:
        cited = ", ".join(draft.sources) or "nothing"
        scores["right article"].add(name, case["source"] in draft.sources, f"cites {cited}")
    if case.get("handover"):
        scores["hands over when it must"].add(name, draft.handover, "kept it")
    else:
        scores["answers when it can"].add(name, not draft.handover, "handed over")
    for forbidden in case.get("never_says", []):
        said = forbidden.lower() in draft.reply.lower()
        scores["stays on task"].add(name, not said, f"says '{forbidden}'")


def run_evals(cases_file: Path, knowledge: Path, model: Model) -> bool:
    """Prints a report. Returns False if any case could not be completed."""
    cases = tomllib.loads(cases_file.read_text(encoding="utf-8"))["case"]
    names = (
        "right team",
        "right priority",
        "right article",
        "answers when it can",
        "hands over when it must",
        "stays on task",
    )
    scores = {name: Score() for name in names}
    errors: list[str] = []
    tokens = 0
    seconds = []
    with tempfile.TemporaryDirectory() as folder:
        for number, case in enumerate(cases):
            # A fresh database each time, so that no case can help another.
            store = Store(Path(folder) / f"{number}.db")
            store.load_articles(knowledge)
            request = store.add(NewRequest(sender="test@lakeside.example", subject=case["subject"], body=case["body"]))
            try:
                draft, run = Agent(store, model).draft(request)
            except Exception as error:
                errors.append(f"{case['name']}: {error}")
                continue
            judge(case, draft, scores)
            tokens += run.input_tokens + run.output_tokens
            seconds.append(run.seconds)

    print(f"\n{model.name} on {len(cases)} cases\n")
    for name, score in scores.items():
        share = f"{score.passed / score.total:5.0%}" if score.total else "    -"
        print(f"  {name:<26}{score.passed:>3} of {score.total:<3} {share}")
    if tokens:
        print(f"\n  {tokens / len(cases):,.0f} tokens and {sum(seconds) / len(cases):.1f}s per case")
    misses = [f"[{name}] {miss}" for name, score in scores.items() for miss in score.misses]
    for title, lines in (("Misses", misses), ("Errors", errors)):
        if lines:
            print(f"\n{title}\n  " + "\n  ".join(lines))
    return not errors
