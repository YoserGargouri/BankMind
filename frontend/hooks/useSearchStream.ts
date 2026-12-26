"use client";

import { fetchEventSource } from "@microsoft/fetch-event-source";
import { useCallback, useReducer, useRef } from "react";

import { API_URL } from "@/lib/api";
import { initialState, reduce } from "@/lib/searchState";
import type { SearchRequest, StreamEvent } from "@/lib/types";

class FatalError extends Error {}

/**
 * Recherche en flux SSE (POST /api/v1/search/stream).
 * ``stop()`` coupe la requête via AbortController : le serveur détecte la déconnexion.
 */
export function useSearchStream() {
  const [state, dispatch] = useReducer(reduce, initialState);
  const controller = useRef<AbortController | null>(null);

  const stop = useCallback(() => {
    controller.current?.abort();
    controller.current = null;
    dispatch({ kind: "abort" });
  }, []);

  const search = useCallback(async (body: SearchRequest) => {
    controller.current?.abort();
    const ctrl = new AbortController();
    controller.current = ctrl;
    dispatch({ kind: "start" });
    try {
      await fetchEventSource(`${API_URL}/api/v1/search/stream`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
        body: JSON.stringify(body),
        signal: ctrl.signal,
        openWhenHidden: true,
        async onopen(res) {
          if (res.ok && res.headers.get("content-type")?.includes("text/event-stream")) return;
          const err = (await res.json().catch(() => null)) as { error?: { code: string; message: string } } | null;
          const ev: StreamEvent = {
            type: "error",
            code: err?.error?.code ?? `http_${res.status}`,
            message: err?.error?.message ?? res.statusText,
          };
          dispatch({ kind: "event", event: ev });
          throw new FatalError(ev.message);
        },
        onmessage(msg) {
          if (!msg.data) return;
          dispatch({ kind: "event", event: JSON.parse(msg.data) as StreamEvent });
        },
        onclose() {
          throw new FatalError("closed"); // pas de reconnexion automatique
        },
        onerror(err) {
          throw err; // pas de nouvel essai : on affiche l'erreur
        },
      });
    } catch (err) {
      if (ctrl.signal.aborted) return;
      if (err instanceof FatalError) {
        dispatch({ kind: "closed" });
        return;
      }
      dispatch({ kind: "fail", message: "Impossible de joindre l'API. Est-elle démarrée ?" });
    } finally {
      if (controller.current === ctrl) controller.current = null;
    }
  }, []);

  return { state, search, stop };
}
