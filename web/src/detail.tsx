import { useState } from "react";
import { type Article, api, type HelpRequest, PRIORITIES, type Priority, TEAMS, type Team } from "./api";

const when = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
const capital = (word: string) => word[0]!.toUpperCase() + word.slice(1);

interface Props {
  request: HelpRequest;
  onChange: () => Promise<void>;
  onBack: () => void;
}

export function Detail({ request, onChange, onBack }: Props) {
  const { draft, run, decision, status } = request;
  return (
    <div className="detail">
      <button type="button" className="plain back" onClick={onBack}>Back to all requests</button>
      <div className="work">
        <article className="message">
          <h2>{request.subject}</h2>
          <p className="meta">
            {request.sender}, {when.format(new Date(request.created_at))}, {request.id}
          </p>
          <p className="text">{request.body}</p>
        </article>
        {(status === "new" || status === "drafting") && (
          <p className="drafting" role="status">Reading the articles and writing a draft</p>
        )}
        {status === "ready" && draft && <Decide request={request} draft={draft} onChange={onChange} />}
        {status === "failed" && <Failed request={request} onChange={onChange} />}
        {status === "approved" && decision && (
          <section className="closed">
            <h3>Approved reply</h3>
            <p className="meta">
              {capital(decision.team!)}, {decision.priority} priority, {when.format(new Date(decision.at))}
              {decision.edited ? ", changed by a person" : ""}
            </p>
            <p className="text">{decision.reply}</p>
          </section>
        )}
        {status === "manual" && decision && (
          <section className="closed">
            <h3>Handled by a person</h3>
            <p className="text">{decision.reason}</p>
          </section>
        )}
      </div>
      {draft && run && (
        <aside>
          {draft.sources.length > 0 && (
            <section>
              <h3>Based on</h3>
              {draft.sources.map((id) => <Source key={id} id={id} />)}
            </section>
          )}
          <section>
            <h3>What the agent did</h3>
            <ol>
              {run.steps.map((step, i) => (
                <li key={i} className={step.kind}>
                  <strong>{step.title}</strong>
                  <span>{step.detail}</span>
                </li>
              ))}
              <li>
                <strong>Handed in a draft</strong>
                <span>After {run.seconds < 1 ? "less than a second" : `${Math.round(run.seconds)} seconds`}</span>
              </li>
            </ol>
          </section>
        </aside>
      )}
    </div>
  );
}

/** Runs an action, shows its error, and reloads either way so the page is never out of date. */
function useAction(onChange: () => Promise<void>) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (caught) {
      setError((caught as Error).message);
    }
    await onChange();
    setBusy(false);
  }
  return { busy, error, run };
}

function Decide({ request, draft, onChange }: { request: HelpRequest; draft: NonNullable<HelpRequest["draft"]>; onChange: Props["onChange"] }) {
  const [reply, setReply] = useState(draft.reply);
  const [team, setTeam] = useState<Team>(draft.team);
  const [priority, setPriority] = useState<Priority>(draft.priority);
  const [reason, setReason] = useState<string | null>(null);
  const { busy, error, run } = useAction(onChange);

  return (
    <form
      className="decide"
      onSubmit={(event) => {
        event.preventDefault();
        void run(() =>
          reason === null
            ? api.approve(request.id, { version: request.version, team, priority, reply })
            : api.reject(request.id, request.version, reason),
        );
      }}
    >
      {draft.handover && (
        <p className="handover">
          <strong>This one needs you.</strong> {draft.handover_reason}
        </p>
      )}
      {draft.duplicate_of && (
        <p>
          Looks like the same problem as <a href={`#${draft.duplicate_of}`}>{draft.duplicate_of}</a>.
        </p>
      )}
      <label>
        Draft reply
        <textarea required rows={12} value={reply} onChange={(e) => setReply(e.target.value)} />
      </label>
      <div className="pair">
        <label>
          Team
          <select value={team} onChange={(e) => setTeam(e.target.value as Team)}>
            {TEAMS.map((t) => <option key={t} value={t}>{capital(t)}</option>)}
          </select>
        </label>
        <label>
          Priority
          <select value={priority} onChange={(e) => setPriority(e.target.value as Priority)}>
            {PRIORITIES.map((p) => <option key={p} value={p}>{capital(p)}</option>)}
          </select>
        </label>
      </div>
      {reason !== null && (
        <label>
          What will you do instead?
          <input autoFocus required maxLength={200} value={reason} onChange={(e) => setReason(e.target.value)} />
        </label>
      )}
      {error && <p className="problem" role="alert">{error}</p>}
      <div className="actions">
        {reason === null ? (
          <>
            <button type="submit" disabled={busy}>Approve reply</button>
            <button type="button" className="plain" onClick={() => setReason("")}>Handle it myself</button>
          </>
        ) : (
          <>
            <button type="submit" disabled={busy}>Close without a reply</button>
            <button type="button" className="plain" onClick={() => setReason(null)}>Keep the draft</button>
          </>
        )}
      </div>
    </form>
  );
}

function Failed({ request, onChange }: { request: HelpRequest; onChange: Props["onChange"] }) {
  const { busy, error, run } = useAction(onChange);
  return (
    <section className="decide">
      <p className="problem">{error ?? request.error}</p>
      <div className="actions">
        <button type="button" disabled={busy} onClick={() => run(() => api.retry(request.id, request.version))}>
          Try again
        </button>
        <button
          type="button"
          className="plain"
          disabled={busy}
          onClick={() => run(() => api.reject(request.id, request.version, "Answered by a person after the draft failed"))}
        >
          Handle it myself
        </button>
      </div>
    </section>
  );
}

function Source({ id }: { id: string }) {
  const [article, setArticle] = useState<Article | null>(null);
  const [missing, setMissing] = useState(false);
  return (
    <details
      onToggle={(event) => {
        if (event.currentTarget.open && !article) api.article(id).then(setArticle, () => setMissing(true));
      }}
    >
      <summary>{article?.title ?? capital(id.replaceAll("-", " "))}</summary>
      <p className="text">{missing ? "This article no longer exists." : (article?.text ?? "Loading")}</p>
    </details>
  );
}
