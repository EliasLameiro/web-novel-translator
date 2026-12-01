import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";

interface ServerEvent {
  type: "job" | "jobs" | "pause" | "work" | "translation" | "translation_progress";
  work_id?: number | null;
  chapter_id?: number | null;
}

/** Sincroniza la interfaz con los eventos SSE de la cola. */
export function useEvents() {
  const client = useQueryClient();

  useEffect(() => {
    let source: EventSource | null = null;

    const open = () => {
      if (source) return;
      source = new EventSource("/api/events");
      source.onmessage = (message) => {
        const event = JSON.parse(message.data) as ServerEvent;
        if (event.chapter_id) client.invalidateQueries({ queryKey: ["read", event.chapter_id] });
        if (event.type === "translation_progress") return;
        if (event.type === "pause") client.invalidateQueries({ queryKey: ["pause"] });
        if (event.type === "jobs") client.invalidateQueries({ queryKey: ["read"] });
        client.invalidateQueries({ queryKey: ["jobs"] });
        client.invalidateQueries({ queryKey: ["works"] });
        if (event.work_id) {
          client.invalidateQueries({ queryKey: ["work", event.work_id] });
          client.invalidateQueries({ queryKey: ["glossary", event.work_id] });
        }
      };
      // EventSource reconecta solo; al reconectar se refresca el estado.
      source.onopen = () => client.invalidateQueries();
    };
    const close = () => {
      source?.close();
      source = null;
    };
    // Chrome admite 6 conexiones por servidor: las pestañas ocultas no deben acapararlas con SSE.
    const onVisibility = () => (document.hidden ? close() : open());

    if (!document.hidden) open();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      document.removeEventListener("visibilitychange", onVisibility);
      close();
    };
  }, [client]);
}
