"""Rules the agent cannot talk its way around, written as plain code.

A prompt asks. These rules decide. `find_problems` sends a draft back to the
agent, and `apply_rules` changes a draft whatever the agent thinks about it.
"""

import re

from .models import PRIORITIES, Article, Draft, NewRequest, Priority

LINK = re.compile(r"https?://[^\s<>()\"']+|\bwww\.[^\s<>()\"']+", re.IGNORECASE)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
ASKS_FOR_PASSWORD = re.compile(
    r"\b(?:send|tell|give|share|reply with|write|confirm|provide)\b"
    r"[^.!?\n]{0,40}\b(?:password|passcode|pin)\b",
    re.IGNORECASE,
)
NEGATED = re.compile(r"\b(?:never|not|don't|nobody|no one)\b", re.IGNORECASE)

SECURITY = "Possible security incident"
SENSITIVE: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        SECURITY,
        re.compile(
            r"\b(?:phish\w*|hacked|virus|malware|ransom\w*"
            r"|(?:gave|entered|typed|shared|told|sent)\b.{0,40}\bpassword"
            r"|clicked\b.{0,30}\b(?:link|attachment)"
            r"|someone (?:else )?(?:is |was |has been )?(?:using|in|logged in\w*) (?:to )?my account)",
            re.IGNORECASE | re.DOTALL,
        ),
    ),
    (
        "Someone may be at risk",
        re.compile(
            r"\b(?:bull(?:y|ied|ying)|harass\w*|threat(?:s|en\w*)?|blackmail\w*|unsafe|afraid|scared"
            r"|hurt (?:me|myself|him|her|them|himself|herself|themselves))\b",
            re.IGNORECASE,
        ),
    ),
)


def _contacts(text: str) -> set[str]:
    return {c.rstrip(".,;:!?").lower() for c in LINK.findall(text) + EMAIL.findall(text)}


def find_problems(draft: Draft, opened: dict[str, Article], solved_ids: set[str]) -> list[str]:
    """What is wrong with a draft, in words the agent can act on. Empty means it may go to a person."""
    problems = []
    if not draft.reply.strip():
        problems.append("The reply is empty.")
    unknown = [s for s in draft.sources if s not in opened]
    if unknown:
        problems.append(f"You cite {', '.join(unknown)}, which no search returned. Cite only articles you found.")
    if not draft.sources and not draft.handover:
        problems.append("The reply has no source. Find an article that supports it, or hand over to a person.")
    if draft.duplicate_of and draft.duplicate_of not in solved_ids:
        problems.append(f"{draft.duplicate_of} is not a ticket you found. Use null if there is no duplicate.")
    if draft.handover and not (draft.handover_reason or "").strip():
        problems.append("Say why a person has to deal with this.")
    known = set[str]().union(*(_contacts(opened[s].text) for s in draft.sources if s in opened))
    invented = _contacts(draft.reply) - known
    if invented:
        problems.append(f"These are not in the articles you cite: {', '.join(sorted(invented))}. Remove them.")
    for sentence in re.split(r"(?<=[.!?])\s+|\n", draft.reply):
        if ASKS_FOR_PASSWORD.search(sentence) and not NEGATED.search(sentence):
            problems.append("The reply asks for a password. The helpdesk never does that.")
            break
    return problems


def apply_rules(request: NewRequest, draft: Draft) -> tuple[Draft, list[str]]:
    """Raises sensitive requests to a person, whatever the agent decided."""
    text = f"{request.subject}\n{request.body}"
    reasons = [reason for reason, pattern in SENSITIVE if pattern.search(text)]
    if not reasons:
        return draft, []
    priority: Priority = max(draft.priority, "high", key=PRIORITIES.index)
    changed = draft.model_copy(
        update={
            "handover": True,
            "priority": priority,
            "team": "security" if SECURITY in reasons else draft.team,
            "handover_reason": draft.handover_reason if draft.handover else "; ".join(reasons),
        }
    )
    return changed, reasons if changed != draft else []
