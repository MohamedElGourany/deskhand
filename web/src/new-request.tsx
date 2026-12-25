import { type FormEvent, useState } from "react";
import { api } from "./api";

export function NewRequest({ onDone }: { onDone: (back: boolean) => void }) {
  const [form, setForm] = useState({ sender: "", subject: "", body: "" });
  const [state, setState] = useState<{ busy?: boolean; error?: string; sent?: string }>({});
  const set = (field: keyof typeof form) => (event: { target: { value: string } }) =>
    setForm({ ...form, [field]: event.target.value });

  async function submit(event: FormEvent) {
    event.preventDefault();
    setState({ busy: true });
    try {
      const { id } = await api.send(form);
      setState({ sent: id });
      onDone(false);
    } catch (error) {
      setState({ error: (error as Error).message });
    }
  }

  if (state.sent) {
    return (
      <div className="page">
        <div>
          <h1>Your request is in</h1>
          <p>The number is {state.sent}. The helpdesk will answer by email.</p>
          <a className="button" href={`#${state.sent}`}>Open it as staff</a>
        </div>
      </div>
    );
  }
  return (
    <div className="page">
      <form onSubmit={submit}>
        <h1>What can we help with?</h1>
        {state.error && <p className="problem" role="alert">{state.error}</p>}
        <label>
          Your email address
          <input type="email" autoComplete="email" required maxLength={200} value={form.sender} onChange={set("sender")} />
        </label>
        <label>
          Subject
          <input required maxLength={200} value={form.subject} onChange={set("subject")} />
        </label>
        <label>
          What happened?
          <textarea required rows={7} maxLength={8000} value={form.body} onChange={set("body")} />
        </label>
        <div className="actions">
          <button type="submit" disabled={state.busy}>Send request</button>
          <button type="button" className="plain" onClick={() => onDone(true)}>Back to all requests</button>
        </div>
      </form>
    </div>
  );
}
