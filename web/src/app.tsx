import { useCallback, useEffect, useState } from "react";
import { ApiError, api, type HelpRequest, signIn, type Summary } from "./api";
import { Detail } from "./detail";
import { NewRequest } from "./new-request";

const WAITING = ["new", "drafting"];
const OPEN = ["ready", "failed"];
const RANK = { urgent: 0, high: 1, normal: 2, low: 3 };

/** Most pressing first. A failed draft has no priority yet, so it goes on top. */
function byPriority(a: HelpRequest, b: HelpRequest): number {
  const rank = (r: HelpRequest) => (r.draft ? RANK[r.draft.priority] : -1);
  return rank(a) - rank(b) || a.created_at.localeCompare(b.created_at);
}

function useHash(): [string, (value: string) => void] {
  const read = () => location.hash.slice(1);
  const [hash, setHash] = useState(read);
  useEffect(() => {
    const update = () => setHash(read());
    addEventListener("hashchange", update);
    return () => removeEventListener("hashchange", update);
  }, []);
  return [hash, (value) => (location.hash = value)];
}

export function App() {
  const [requests, setRequests] = useState<HelpRequest[] | null>(null);
  const [summary, setSummary] = useState<Summary | null>(null);
  const [problem, setProblem] = useState<ApiError | null>(null);
  const [hash, go] = useHash();

  const load = useCallback(async () => {
    try {
      const [list, numbers] = await Promise.all([api.list(), api.summary()]);
      setRequests(list);
      setSummary(numbers);
      setProblem(null);
    } catch (error) {
      if (error instanceof ApiError) setProblem(error);
      else throw error;
    }
  }, []);

  const locked = problem?.status === 401;
  useEffect(() => {
    void load();
    if (locked) return;
    const timer = setInterval(() => document.hidden || void load(), 3000);
    return () => clearInterval(timer);
  }, [load, locked]);

  if (hash === "new") return <NewRequest onDone={(back) => { void load(); if (back) go(""); }} />;
  if (locked) return <SignIn onSubmit={load} />;

  const groups = [
    { title: "To decide", items: (requests ?? []).filter((r) => OPEN.includes(r.status)).sort(byPriority) },
    { title: "Being drafted", items: (requests ?? []).filter((r) => WAITING.includes(r.status)) },
    { title: "Done", items: (requests ?? []).filter((r) => ["approved", "manual"].includes(r.status)) },
  ];
  const current = requests?.find((r) => r.id === hash);

  return (
    <div className={current ? "layout showing-detail" : "layout"}>
      <nav aria-label="Requests">
        <header>
          <h1>Deskhand</h1>
          <a href="#new">New request</a>
        </header>
        {problem && <p className="offline" role="alert">{problem.message}</p>}
        {groups.map(({ title, items }) =>
          items.length === 0 ? null : (
            <section key={title}>
              <h2>{title}</h2>
              <ul>
                {items.map((r) => (
                  <li key={r.id}>
                    <a href={`#${r.id}`} aria-current={r.id === hash ? "true" : undefined}>
                      <strong>{r.subject}</strong>
                      <span>
                        {r.status === "failed" && "Could not be drafted"}
                        {OPEN.includes(r.status) && r.draft && (
                          <>
                            <b className={r.draft.priority}>{r.draft.priority}</b>
                            {r.draft.handover ? ", needs you" : `, ${r.draft.team}`}
                          </>
                        )}
                        {WAITING.includes(r.status) && r.sender}
                        {r.status === "approved" && "Approved"}
                        {r.status === "manual" && "Handled by a person"}
                      </span>
                    </a>
                  </li>
                ))}
              </ul>
            </section>
          ),
        )}
        {summary && (
          <footer>
            <p>Drafts by {summary.model}</p>
            {summary.approved > 0 && (
              <p>
                {summary.approved_unchanged} of {summary.approved} approved without changes
              </p>
            )}
          </footer>
        )}
      </nav>
      <main>
        {current ? (
          // A new version means new data, so the form starts over with it.
          <Detail key={`${current.id}-${current.version}`} request={current} onChange={load} onBack={() => go("")} />
        ) : (
          <div className="empty">
            {requests?.length === 0 ? (
              <>
                <h2>No requests yet</h2>
                <p>Send one to see how it is drafted.</p>
                <a className="button" href="#new">New request</a>
              </>
            ) : (
              requests && <h2>{groups[0]!.items.length === 0 ? "Nothing to decide right now" : "Choose a request"}</h2>
            )}
          </div>
        )}
      </main>
    </div>
  );
}

function SignIn({ onSubmit }: { onSubmit: () => void }) {
  const [value, setValue] = useState("");
  return (
    <div className="page">
      <form
        onSubmit={(event) => {
          event.preventDefault();
          signIn(value);
          onSubmit();
        }}
      >
        <h1>Staff sign-in</h1>
        <label>
          Staff token
          <input type="password" autoComplete="current-password" required value={value} onChange={(e) => setValue(e.target.value)} />
        </label>
        <button type="submit">Sign in</button>
      </form>
    </div>
  );
}
