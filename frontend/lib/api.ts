import type { Chunk, HistoryItem } from "./types";

export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    public readonly code: string,
    message: string,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
  });
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as { error?: { code: string; message: string } } | null;
    throw new ApiError(res.status, body?.error?.code ?? "http_error", body?.error?.message ?? res.statusText);
  }
  return (await res.json()) as T;
}

export const getChunk = (id: string) => request<Chunk>(`/api/v1/chunks/${encodeURIComponent(id)}`);

export const getHistory = (sessionId: string, limit = 10) =>
  request<{ items: HistoryItem[]; total: number }>(
    `/api/v1/history?session_id=${encodeURIComponent(sessionId)}&limit=${limit}`,
  );

/** Identifiant de session du navigateur (journal d'audit côté serveur). */
export function sessionId(): string {
  const fallback = () => crypto.randomUUID();
  try {
    const saved = window.sessionStorage.getItem("bankmind.session");
    if (saved) return saved;
    const fresh = fallback();
    window.sessionStorage.setItem("bankmind.session", fresh);
    return fresh;
  } catch {
    return fallback();
  }
}
