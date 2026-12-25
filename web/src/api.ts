export const TEAMS = ["accounts", "network", "devices", "software", "security", "office"] as const;
export const PRIORITIES = ["urgent", "high", "normal", "low"] as const;
export type Team = (typeof TEAMS)[number];
export type Priority = (typeof PRIORITIES)[number];

export interface Draft {
  summary: string;
  team: Team;
  priority: Priority;
  reply: string;
  sources: string[];
  duplicate_of: string | null;
  handover: boolean;
  handover_reason: string | null;
}

export interface HelpRequest {
  id: string;
  sender: string;
  subject: string;
  body: string;
  status: "new" | "drafting" | "ready" | "approved" | "manual" | "failed";
  version: number;
  created_at: string;
  draft: Draft | null;
  run: {
    model: string;
    steps: { kind: "tool" | "rejected" | "rule"; title: string; detail: string }[];
    seconds: number;
  } | null;
  error: string | null;
  decision: { reply?: string; team?: Team; priority?: Priority; edited?: boolean; reason?: string; at: string } | null;
}

export interface Article {
  id: string;
  title: string;
  text: string;
}

export interface Summary {
  model: string;
  approved: number;
  approved_unchanged: number;
  median_seconds: number | null;
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

const TOKEN = "deskhand-token";
let token = "";
try {
  token = sessionStorage.getItem(TOKEN) ?? "";
} catch {
  // Storage can be switched off. The token then lasts until the page is closed.
}

export function signIn(value: string): void {
  token = value;
  try {
    sessionStorage.setItem(TOKEN, value);
  } catch {
    // See above.
  }
}

async function call<T>(path: string, body?: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method: body === undefined ? "GET" : "POST",
      headers: {
        ...(token ? { authorization: `Bearer ${token}` } : {}),
        ...(body === undefined ? {} : { "content-type": "application/json" }),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "Deskhand cannot be reached. Check that the server is running.");
  }
  if (!response.ok) {
    const { detail } = (await response.json().catch(() => ({}))) as { detail?: unknown };
    throw new ApiError(
      response.status,
      typeof detail === "string" ? detail : response.status === 422 ? "Please check what you entered." : "Something went wrong.",
    );
  }
  return (await response.json()) as T;
}

export const api = {
  list: () => call<HelpRequest[]>("/requests"),
  summary: () => call<Summary>("/summary"),
  article: (id: string) => call<Article>(`/articles/${encodeURIComponent(id)}`),
  send: (request: { sender: string; subject: string; body: string }) => call<{ id: string }>("/requests", request),
  approve: (id: string, decision: { version: number; team: Team; priority: Priority; reply: string }) =>
    call<HelpRequest>(`/requests/${id}/approve`, decision),
  reject: (id: string, version: number, reason: string) =>
    call<HelpRequest>(`/requests/${id}/reject`, { version, reason }),
  retry: (id: string, version: number) => call<HelpRequest>(`/requests/${id}/retry?version=${version}`, {}),
};
