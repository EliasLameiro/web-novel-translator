import { useEffect, useSyncExternalStore } from "react";

export type Theme = "dark" | "light" | "sepia";

export interface ReaderPrefs {
  theme: Theme;
  fontSize: number;
  lineHeight: number;
  width: number;
}

const KEY = "reader-prefs";
const DEFAULTS: ReaderPrefs = { theme: "dark", fontSize: 19, lineHeight: 1.7, width: 720 };

function load(): ReaderPrefs {
  try {
    return { ...DEFAULTS, ...JSON.parse(localStorage.getItem(KEY) ?? "{}") };
  } catch {
    return DEFAULTS;
  }
}

let current = load();
const listeners = new Set<() => void>();

export function updatePrefs(change: Partial<ReaderPrefs>) {
  current = { ...current, ...change };
  try {
    localStorage.setItem(KEY, JSON.stringify(current));
  } catch {
    // sin localStorage: preferencias solo en memoria
  }
  listeners.forEach((listener) => listener());
}

export function useReaderPrefs(): ReaderPrefs {
  return useSyncExternalStore(
    (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    () => current,
  );
}

export function useApplyTheme() {
  const { theme } = useReaderPrefs();
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);
}
