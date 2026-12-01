import { useState, type CSSProperties } from "react";
import { errorText } from "../api/client";
import type { Work } from "../api/types";

const LANGUAGES: [string, string][] = [
  ["ko", "Coreano"],
  ["zh", "Chino"],
  ["ja", "Japonés"],
  ["en", "Inglés"],
  ["es", "Español"],
  ["fr", "Francés"],
  ["pt", "Portugués"],
  ["it", "Italiano"],
  ["de", "Alemán"],
  ["ru", "Ruso"],
];

/** Número real del capítulo o, si no se conoce, su posición. */
export function chapterNumber(chapter: { number: number | null; position: number }): number {
  return chapter.number ?? chapter.position;
}

/** Dominio sin `www.` ni `m.`, como `source_host` en el backend. */
export function hostName(url: string): string {
  try {
    return new URL(url).hostname.replace(/^(www|m)\./, "");
  } catch {
    return url;
  }
}

export function languageName(code: string): string {
  if (code === "auto") return "Auto";
  return LANGUAGES.find(([value]) => value === code)?.[1] ?? code.toUpperCase();
}

function titleHue(title: string): number {
  let hash = 0;
  for (const char of title) hash = (hash * 31 + char.charCodeAt(0)) % 360;
  return hash;
}

export function Cover({ work }: { work: Work }) {
  const [broken, setBroken] = useState(false);
  const title = work.translated_title || work.title;
  if (work.cover_url && !broken) {
    return <img className="cover" src={work.cover_url} alt="" referrerPolicy="no-referrer" onError={() => setBroken(true)} />;
  }
  return (
    <div className="cover placeholder" style={{ "--hue": titleHue(title) } as CSSProperties} aria-hidden>
      <span className="cover-title">{title}</span>
      <span className="cover-rule" />
    </div>
  );
}

export function LanguageSelect(props: {
  value: string;
  onChange: (value: string) => void;
  allowAuto?: boolean;
  id?: string;
}) {
  return (
    <select id={props.id} value={props.value} onChange={(e) => props.onChange(e.target.value)}>
      {props.allowAuto && <option value="auto">Detectar</option>}
      {LANGUAGES.map(([code, name]) => (
        <option key={code} value={code}>
          {name}
        </option>
      ))}
    </select>
  );
}

export function ErrorNote({ error }: { error: unknown }) {
  const text = errorText(error);
  return text ? <p className="note error">{text}</p> : null;
}

export function ProgressBar({ done, total }: { done: number; total: number }) {
  const percent = total > 0 ? Math.round((done / total) * 100) : 0;
  return (
    <div className="progress" role="progressbar" aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100}>
      <div style={{ width: `${percent}%` }} />
    </div>
  );
}

export function plural(count: number, one: string, many: string): string {
  return `${count} ${count === 1 ? one : many}`;
}

/** Pide confirmación en el propio botón, sin diálogos del navegador. */
export function ConfirmButton(props: {
  label: string;
  question: string;
  confirmLabel?: string;
  onConfirm: () => void;
  danger?: boolean;
  disabled?: boolean;
}) {
  const [asking, setAsking] = useState(false);
  if (!asking) {
    return (
      <button type="button" className={props.danger ? "danger" : undefined} disabled={props.disabled} onClick={() => setAsking(true)}>
        {props.label}
      </button>
    );
  }
  return (
    <span className="confirm" role="group">
      <span>{props.question}</span>
      <button
        type="button"
        className={props.danger ? "danger" : "primary"}
        onClick={() => {
          setAsking(false);
          props.onConfirm();
        }}
      >
        {props.confirmLabel ?? "Sí"}
      </button>
      <button type="button" onClick={() => setAsking(false)}>
        Cancelar
      </button>
    </span>
  );
}
