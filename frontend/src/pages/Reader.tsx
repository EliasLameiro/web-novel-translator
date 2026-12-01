import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { api } from "../api/client";
import type { ReadPayload } from "../api/types";
import { ConfirmButton, ErrorNote, ProgressBar, chapterNumber, hostName, plural } from "../components/common";
import { PauseBanner } from "../components/PauseBanner";
import { updatePrefs, useReaderPrefs, type Theme } from "../hooks/useReaderPrefs";

const SAVE_DELAY_MS = 1000;

function scrollRatio(): number {
  const range = document.documentElement.scrollHeight - window.innerHeight;
  return range > 0 ? Math.min(1, Math.max(0, window.scrollY / range)) : 0;
}

function Preferences() {
  const prefs = useReaderPrefs();
  const themes: [Theme, string, string][] = [
    ["dark", "Oscuro", "#111217"],
    ["sepia", "Sepia", "#f1e7d3"],
    ["light", "Claro", "#ffffff"],
  ];
  return (
    <div className="prefs">
      <div className="row">
        {themes.map(([theme, label, color]) => (
          <button key={theme} className={prefs.theme === theme ? "active" : ""} onClick={() => updatePrefs({ theme })}>
            <span className="swatch" style={{ background: color }} />
            {label}
          </button>
        ))}
      </div>
      <label>
        Tamaño de letra: {prefs.fontSize}px
        <input type="range" min={14} max={30} value={prefs.fontSize} onChange={(e) => updatePrefs({ fontSize: Number(e.target.value) })} />
      </label>
      <label>
        Interlineado: {prefs.lineHeight.toFixed(1)}
        <input type="range" min={1.3} max={2.4} step={0.1} value={prefs.lineHeight} onChange={(e) => updatePrefs({ lineHeight: Number(e.target.value) })} />
      </label>
      <label>
        Ancho del texto: {prefs.width}px
        <input type="range" min={480} max={1100} step={20} value={prefs.width} onChange={(e) => updatePrefs({ width: Number(e.target.value) })} />
      </label>
    </div>
  );
}

function ManualText({ chapterId }: { chapterId: number }) {
  const [text, setText] = useState("");
  const client = useQueryClient();
  const save = useMutation({
    mutationFn: () => api.put(`/chapters/${chapterId}/text`, { text }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["read", chapterId] }),
  });
  return (
    <div className="stack">
      <label>
        Pega aquí el texto original del capítulo
        <textarea rows={8} value={text} onChange={(e) => setText(e.target.value)} />
      </label>
      <ErrorNote error={save.error} />
      <div>
        <button className="primary" disabled={!text.trim() || save.isPending} onClick={() => save.mutate()}>
          Traducir este texto
        </button>
      </div>
    </div>
  );
}

function Status({ data }: { data: ReadPayload }) {
  const client = useQueryClient();
  const retry = useMutation({
    mutationFn: () => api.post(`/chapters/${data.id}/retranslate`),
    onSuccess: () => client.invalidateQueries({ queryKey: ["read", data.id] }),
  });

  if (data.translated) return null;

  if (data.job) {
    const total = data.job.total || data.total_paragraphs;
    return (
      <div className="reader-status">
        <p>
          {data.job.status === "queued" ? "En cola para traducir" : "Traduciendo…"}
          {data.job.status === "queued" && data.job.ahead > 0 && ` (${plural(data.job.ahead, "trabajo", "trabajos")} por delante)`}
          {data.job.status === "running" && total > 0 && ` ${data.job.done} de ${total} párrafos`}
        </p>
        <ProgressBar done={data.job.done} total={total} />
        {data.job.error && <p className="note warn">{data.job.error}. Se volverá a intentar.</p>}
      </div>
    );
  }

  const message = data.chapter_error ?? data.failure;
  return (
    <div className="reader-status stack">
      {message ? <p className="note error">{message}</p> : <p className="muted">Preparando el capítulo…</p>}
      {message && (
        <div className="row">
          <button disabled={retry.isPending} onClick={() => retry.mutate()}>
            Reintentar
          </button>
          {data.url && (
            <a className="button" href={data.url} target="_blank" rel="noreferrer">
              Abrir la web original
            </a>
          )}
        </div>
      )}
      {(data.chapter_status === "locked" || data.chapter_status === "failed") && <ManualText chapterId={data.id} />}
    </div>
  );
}

function GlossaryForm({ workId, onDone }: { workId: number; onDone: () => void }) {
  const [source, setSource] = useState("");
  const [target, setTarget] = useState("");
  const add = useMutation({
    mutationFn: () => api.post<{ affected: number }>(`/works/${workId}/glossary`, { source, target }),
  });
  if (add.data) {
    return (
      <p className="note">
        Añadido.{" "}
        {add.data.affected > 0 && (
          <>
            Aparece en {plural(add.data.affected, "capítulo traducido", "capítulos traducidos")}; puedes volver a traducir desde{" "}
            <Link to={`/works/${workId}/glossary`}>el glosario</Link>.{" "}
          </>
        )} <button onClick={onDone}>Cerrar</button>
      </p>
    );
  }
  return (
    <form
      className="row"
      onSubmit={(event) => {
        event.preventDefault();
        add.mutate();
      }}
    >
      <label>
        Original
        <input value={source} onChange={(e) => setSource(e.target.value)} autoFocus />
      </label>
      <label>
        Traducción
        <input value={target} onChange={(e) => setTarget(e.target.value)} />
      </label>
      <button className="primary" disabled={!source.trim() || !target.trim() || add.isPending}>
        Añadir
      </button>
      <button type="button" onClick={onDone}>
        Cancelar
      </button>
      <ErrorNote error={add.error} />
    </form>
  );
}

function ReaderTools(props: { data: ReadPayload; showOriginal: boolean; onToggleOriginal: () => void }) {
  const { data } = props;
  const client = useQueryClient();
  const [glossary, setGlossary] = useState(false);
  const retranslate = useMutation({
    mutationFn: () => api.post(`/chapters/${data.id}/retranslate`),
    onSuccess: () => client.invalidateQueries({ queryKey: ["read", data.id] }),
  });
  const hasText = data.total_paragraphs > 0;
  if (!hasText) return null;
  return (
    <>
      <div className="reader-tools">
        <button onClick={props.onToggleOriginal}>{props.showOriginal ? "Ver la traducción" : "Ver el original"}</button>
        {data.translated && (
          <ConfirmButton
            label="Retraducir"
            question="¿Volver a traducir este capítulo?"
            disabled={retranslate.isPending}
            onConfirm={() => retranslate.mutate()}
          />
        )}
        <button onClick={() => setGlossary(!glossary)}>Añadir al glosario</button>
      </div>
      {glossary && <GlossaryForm workId={data.work_id} onDone={() => setGlossary(false)} />}
      <ErrorNote error={retranslate.error} />
    </>
  );
}

export default function Reader() {
  const chapterId = Number(useParams().chapterId);
  const navigate = useNavigate();
  const client = useQueryClient();
  const prefs = useReaderPrefs();
  const [showPrefs, setShowPrefs] = useState(false);
  const [showOriginal, setShowOriginal] = useState(false);
  const restoredFor = useRef<number | null>(null);
  const [progress, setProgress] = useState(0);
  const [barHidden, setBarHidden] = useState(false);

  // Progreso de lectura y cabecera que se oculta al bajar.
  useEffect(() => {
    let lastY = window.scrollY;
    const onScroll = () => {
      const y = window.scrollY;
      setProgress(scrollRatio());
      if (Math.abs(y - lastY) > 8) {
        setBarHidden(y > lastY && y > 120);
        lastY = y;
      }
    };
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, [chapterId]);

  const read = useQuery({
    queryKey: ["read", chapterId],
    queryFn: () => api.get<ReadPayload>(`/chapters/${chapterId}/read`),
    // Hasta que esté traducido: la primera lectura puede llegar antes de que `open` cree el trabajo.
    refetchInterval: (query) => (query.state.data?.translated ? false : 4000),
  });
  const data = read.data;

  const original = useQuery({
    queryKey: ["original", chapterId],
    queryFn: () => api.get<{ title: string; paragraphs: string[] }>(`/chapters/${chapterId}/original`),
    enabled: showOriginal,
  });

  useEffect(() => {
    setShowOriginal(false);
    window.scrollTo(0, 0);
    api.post(`/chapters/${chapterId}/open`).then(() => {
      client.invalidateQueries({ queryKey: ["read", chapterId] });
    });
  }, [chapterId, client]);

  // Restaurar la posición solo con el capítulo completo.
  useEffect(() => {
    if (!data?.translated || restoredFor.current === chapterId) return;
    restoredFor.current = chapterId;
    if (data.scroll_ratio > 0) {
      requestAnimationFrame(() => {
        const range = document.documentElement.scrollHeight - window.innerHeight;
        window.scrollTo(0, range * data.scroll_ratio);
      });
    }
  }, [chapterId, data?.translated, data?.scroll_ratio]);

  const workId = data?.work_id;
  const translated = data?.translated;
  useEffect(() => {
    if (!workId || !translated) return;
    let timer: number | undefined;
    const onScroll = () => {
      window.clearTimeout(timer);
      timer = window.setTimeout(() => {
        api.put(`/works/${workId}/progress`, { chapter_id: chapterId, scroll_ratio: scrollRatio() });
      }, SAVE_DELAY_MS);
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      window.removeEventListener("scroll", onScroll);
      window.clearTimeout(timer);
    };
  }, [workId, translated, chapterId]);

  const prevId = data?.prev_id;
  const nextId = data?.next_id;
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.target instanceof HTMLTextAreaElement || event.target instanceof HTMLInputElement) return;
      if (event.key === "ArrowLeft" && prevId) navigate(`/read/${prevId}`);
      if (event.key === "ArrowRight" && nextId) navigate(`/read/${nextId}`);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [prevId, nextId, navigate]);

  const navigation = data && (
    <div className="reader-nav">
      <button disabled={!data.prev_id} onClick={() => navigate(`/read/${data.prev_id}`)}>
        ‹ Anterior
      </button>
      <Link className="button" to={`/works/${data.work_id}`}>
        Índice
      </Link>
      <button disabled={!data.next_id} onClick={() => navigate(`/read/${data.next_id}`)}>
        Siguiente ›
      </button>
    </div>
  );

  return (
    <div className="reader">
      <div className="read-progress" style={{ width: `${progress * 100}%` }} />
      <header className={barHidden && !showPrefs ? "reader-top hidden" : "reader-top"}>
        <div className="reader-top-inner">
          <Link to={data ? `/works/${data.work_id}` : "/"}>‹ {data?.work_title ?? "Volver"}</Link>
          <button className={showPrefs ? "active" : "ghost"} aria-expanded={showPrefs} aria-label="Ajustes de lectura" onClick={() => setShowPrefs(!showPrefs)}>
            Aa
          </button>
        </div>
      </header>
      <PauseBanner />
      {showPrefs && <Preferences />}
      <ErrorNote error={read.error} />

      {data && (
        <article style={{ fontSize: prefs.fontSize, lineHeight: prefs.lineHeight, maxWidth: prefs.width }}>
          <p className="kicker">
            Capítulo {chapterNumber(data)}
            {data.url && (
              <>
                {" · "}
                <a href={data.url} target="_blank" rel="noreferrer">
                  {hostName(data.url)}
                </a>
              </>
            )}
          </p>
          <h1>{showOriginal && original.data ? original.data.title : data.title}</h1>
          {showOriginal ? (
            <div className="original">
              {original.data?.paragraphs.map((paragraph, index) => <p key={index}>{paragraph}</p>)}
              {original.data?.paragraphs.length === 0 && <p className="muted">El texto original aún no se ha descargado.</p>}
            </div>
          ) : (
            <>
              {data.paragraphs.map((paragraph, index) => (
                <p key={index}>{paragraph}</p>
              ))}
              <Status data={data} />
            </>
          )}
          <ReaderTools data={data} showOriginal={showOriginal} onToggleOriginal={() => setShowOriginal(!showOriginal)} />
        </article>
      )}

      {navigation}
      {data?.translated && data.model && (
        <p className="muted credit">
          Traducido con {data.model}
          {data.warnings > 0 && ` · ${plural(data.warnings, "párrafo dudoso", "párrafos dudosos")}`}
        </p>
      )}
    </div>
  );
}
