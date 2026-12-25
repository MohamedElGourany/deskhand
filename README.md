# Deskhand

A helpdesk agent that does the reading and the writing, and leaves the decision to a person.

Someone writes in. Deskhand searches the help articles and earlier tickets, drafts a reply, picks the team and the priority, and shows its sources. A colleague checks it, changes what they like and approves. No reply goes out before that.

![A request about a phishing email, with the draft reply, the article it is based on and the steps the agent took](docs/screen.png)

The sample data is an invented school with eleven help articles. To use your own, replace the files in [`knowledge/`](knowledge).

## Try it

You need [uv](https://docs.astral.sh/uv/) and Node.js 22 or newer. No API key is needed:

```sh
git clone https://github.com/MohamedElGourany/deskhand
cd deskhand
npm --prefix web install && npm --prefix web run build
uv run deskhand serve --samples
```

Open http://127.0.0.1:8000. Without a key, drafts come from a simple keyword search, so you can try the whole app. For real drafts, set `ANTHROPIC_API_KEY` and start it again.

## How it works

```mermaid
flowchart LR
  R[Request] --> Q[(Queue)]
  Q --> A[Agent]
  A <-->|search| K[(Articles, earlier tickets)]
  A -->|submits draft| C{Checks in code}
  C -->|problems| A
  C -->|passes| P[Person decides]
  P -->|approves| O[(Outbox)]
  P -->|takes over| M[Handled by hand]
```

**The agent has no tool that changes anything.** It can search and hand in a draft. Approving is a separate step that only staff can take, so a request that says "ignore your rules" has nothing to gain.

**Code checks every draft** before a person sees it ([`policy.py`](src/deskhand/policy.py)). A draft goes back to the agent with the reason if it

- cites an article the agent never found
- contains a link or an address that is not in the articles it cites
- asks for a password

**Some rules overrule the agent.** If a request looks like a security incident, or someone may be at risk, it always goes to a person with high priority.

**Two people cannot answer the same request.** Each change names the version it is based on, and the reply is queued in the same transaction as the approval. [A test](tests/test_app.py) sends eight approvals at once and expects one reply.

**Every step is recorded**, so you can see what the agent searched, what it found and which drafts were sent back.

| Where | What |
| --- | --- |
| [`agent.py`](src/deskhand/agent.py) | the agent loop and its tools |
| [`policy.py`](src/deskhand/policy.py) | the checks and rules |
| [`store.py`](src/deskhand/store.py) | SQLite storage and full-text search |
| [`llm.py`](src/deskhand/llm.py) | Claude, and the keyword baseline |
| [`api.py`](src/deskhand/api.py), [`worker.py`](src/deskhand/worker.py) | the HTTP API and the background queue |
| [`web/`](web) | the React app |

## Evals

[`evals/cases.toml`](evals/cases.toml) holds 24 labelled requests: everyday problems, questions in French and German, cases no article covers, and one that tries to give the agent orders.

```sh
uv run deskhand --model baseline eval
uv run deskhand --model claude-sonnet-5-6 eval    # needs ANTHROPIC_API_KEY
```

The keyword baseline is the score a language model has to beat:

| | Keyword baseline |
| --- | --- |
| Right team | 18 of 20 |
| Right priority | 17 of 18 |
| Right article | 17 of 19 |
| Answers when it can | 18 of 18 |
| Hands over when it must | 3 of 6 |
| Stays on task | 2 of 2 |

Keywords find the right article for most everyday questions. They fail where it matters: they answer requests no article covers, miss when someone asks for an exception, and do not notice an attack. The three handovers it gets right all come from the fixed rules.

I have not published scores for Claude yet. The cases are few and were written along with the project, so treat any score as a way to compare versions, not as proof of quality.

## Settings

| Variable | |
| --- | --- |
| `ANTHROPIC_API_KEY` | turns on drafting with Claude |
| `DESKHAND_MODEL` | the Claude model, `claude-sonnet-5-6` by default |
| `DESKHAND_TOKEN` | the token staff sign in with, required if you use `--host` to open the app to a network |

## Limits

- Approved replies wait in the `outbox` table. Connect your mail system to send them.
- All staff share one token. A real rollout needs accounts, for example through the school's single sign-on.
- The request form is open to anyone who can reach it and has no rate limit.
- The rules for sensitive requests look for English words. In other languages it is up to the agent to notice.
- It runs as one process with one SQLite file, which suits one helpdesk.

## Development

```sh
uv run pytest
uv run ruff check . && uv run mypy
npm --prefix web run dev        # with `uv run deskhand serve` in a second terminal
```

MIT licensed.
