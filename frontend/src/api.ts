// The only module that calls the backend. Types come from api-types.ts, which
// is generated from backend/app/contracts.py with `npm run types`.
import type { components } from "./api-types";

type Schemas = components["schemas"];
export type AppStatus = Schemas["AppStatus"];
export type Block = Schemas["Block"];
export type CheckRun = Schemas["CheckRun"];
export type Finding = Schemas["Finding"];
export type ParsedDocument = Schemas["ParsedDocument"];
export type Rule = Schemas["Rule"];
export type RuleGuide = Schemas["RuleGuide"];
export type RuleResult = Schemas["RuleResult"];

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, init);
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail = body?.detail;
    throw new Error(typeof detail === "string" ? detail : `Request failed (${response.status})`);
  }
  return response.status === 204 ? (undefined as T) : response.json();
}

function send<T>(method: string, path: string, body?: unknown): Promise<T> {
  return request(path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export const api = {
  status: () => request<AppStatus>("/status"),

  listRules: () => request<Rule[]>("/rules"),
  createRule: (text: string) => send<Rule>("POST", "/rules", { text }),
  /** Suggests a wording for every rule that has none yet. */
  refineRules: () => send<Rule[]>("POST", "/rules/refine"),
  approveRule: (id: string, wording: string) => {
    const guide: RuleGuide = {
      interpretation: wording,
      counts: [],
      does_not_count: [],
      tricky_examples: [],
    };
    return send<Rule>("POST", `/rules/${id}/approve`, guide);
  },
  setRuleEnabled: (id: string, enabled: boolean) => send<Rule>("PATCH", `/rules/${id}`, { enabled }),
  deleteRule: (id: string) => send<void>("DELETE", `/rules/${id}`),

  listRuns: () => request<CheckRun[]>("/runs"),
  getRun: (id: string) => request<CheckRun>(`/runs/${id}`),
  getDocument: (runId: string) => request<ParsedDocument>(`/runs/${runId}/document`),
  imageUrl: (runId: string, imageId: string) => `/api/runs/${runId}/images/${imageId}`,
  startRun: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<CheckRun>("/runs", { method: "POST", body: form });
  },
};

export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}
