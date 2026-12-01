import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { api } from "../api/client";
import type { ChapterRow, Engine, ExportPreview, Work } from "../api/types";
import { ConfirmButton, Cover, ErrorNote, LanguageSelect, ProgressBar, chapterNumber, languageName, plural } from "../components/common";

const parseOptional = (value: string) => (value.trim() === "" ? undefined : Number(value));

function chapterState(chapter: ChapterRow): string {
  if (chapter.job_status === "running") return "Traduciendo…";
  if (chapter.job_status === "queued") return "En cola";
  if (chapter.translated) return "Traducido";
  if (chapter.status === "locked") return "Restringido";
  if (chapter.status === "failed") return "Error";
  return "";
}

function ChapterState({ chapter }: { chapter: ChapterRow }) {
  const label = chapterState(chapter);
  if (!label) return null;
  const tone = chapter.job_status === "running" ? "running" : chapter.translated ? "ok" : chapter.status === "failed" ? "failed" : "";
  return (
    <span className={`state ${tone}`}>
      <span className="dot" />
      {label}
    </span>
  );
}

function Downloads({ work }: { work: Work }) {
  const [first, setFirst] = useState("");
  const [last, setLast] = useState("");
  const [format, setFormat] = useState<"epub" | "txt">("epub");

  const range = new URLSearchParams();
  if (parseOptional(first) !== undefined) range.set("first", first);
  if (parseOptional(last) !== undefined) range.set("last", last);
  const query = range.toString();

  const preview = useQuery({
    queryKey: ["work", work.id, "export", query],
    queryFn: () => api.get<ExportPreview>(`/works/${work.id}/export/preview?${query}`),
  });
  const data = preview.data;
  return (
    <details className="panel">
      <summary>
        <h2>Descargar</h2>
      </summary>
      <div className="stack">
      <div className="row">
        <label>
          Desde el capítulo
          <input type="number" min={1} value={first} onChange={(e) => setFirst(e.target.value)} placeholder="1" />
        </label>
        <label>
          Hasta el capítulo
          <input type="number" min={1} value={last} onChange={(e) => setLast(e.target.value)} placeholder="El último" />
        </label>
        <label>
          Formato
          <select value={format} onChange={(e) => setFormat(e.target.value as "epub" | "txt")}>
            <option value="epub">EPUB</option>
            <option value="txt">TXT</option>
          </select>
        </label>
      </div>
      {data && data.missing_count > 0 && (
        <p className="note warn">
          Faltan {data.missing_count} de {data.total} capítulos por traducir. La descarga solo incluirá los ya traducidos; puedes
          traducir el resto en «Traducir capítulos».
        </p>
      )}
      <div className="row">
        {data && data.translated > 0 ? (
          <a className="button primary" href={`/api/works/${work.id}/export?format=${format}&${query}`}>
            Descargar {plural(data.translated, "capítulo", "capítulos")}
          </a>
        ) : (
          <span className="muted">No hay capítulos traducidos en esa selección.</span>
        )}
      </div>
      </div>
    </details>
  );
}

function TranslateRange({ work }: { work: Work }) {
  const [first, setFirst] = useState("");
  const [last, setLast] = useState("");
  const client = useQueryClient();

  const range = new URLSearchParams();
  if (parseOptional(first) !== undefined) range.set("first", first);
  if (parseOptional(last) !== undefined) range.set("last", last);
  const query = range.toString();

  const preview = useQuery({
    queryKey: ["work", work.id, "export", query],
    queryFn: () => api.get<ExportPreview>(`/works/${work.id}/export/preview?${query}`),
  });
  const translate = useMutation({
    mutationFn: () =>
      api.post<{ queued: number }>(`/works/${work.id}/translate`, { first: parseOptional(first), last: parseOptional(last) }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["work", work.id] }),
  });
  const missing = preview.data?.missing_count ?? 0;

  return (
    <details className="panel">
      <summary>
        <h2>Traducir capítulos</h2>
      </summary>
      <div className="stack">
        <p className="muted">
          Los capítulos se traducen solos al abrirlos. Aquí puedes adelantar un tramo; con un modelo local cada capítulo tarda
          unos minutos.
        </p>
        <div className="row">
          <label>
            Desde el capítulo
            <input type="number" min={1} value={first} onChange={(e) => setFirst(e.target.value)} placeholder="1" />
          </label>
          <label>
            Hasta el capítulo
            <input type="number" min={1} value={last} onChange={(e) => setLast(e.target.value)} placeholder="El último" />
          </label>
        </div>
        <div className="row">
          {missing > 0 ? (
            <ConfirmButton
              label={`Traducir ${plural(missing, "capítulo", "capítulos")}`}
              question={`¿Añadir ${plural(missing, "capítulo", "capítulos")} a la cola?`}
              disabled={translate.isPending}
              onConfirm={() => translate.mutate()}
            />
          ) : (
            <span className="muted">Todos los capítulos de ese tramo están traducidos.</span>
          )}
        </div>
        {translate.data && <p className="note">{plural(translate.data.queued, "capítulo añadido", "capítulos añadidos")} a la cola.</p>}
        <ErrorNote error={translate.error} />
      </div>
    </details>
  );
}

function Options({ work }: { work: Work }) {
  const client = useQueryClient();
  const engines = useQuery({ queryKey: ["engines"], queryFn: () => api.get<Engine[]>("/engines") });
  const update = useMutation({
    mutationFn: (change: Partial<Work>) => api.patch<Work>(`/works/${work.id}`, change),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["work", work.id] });
      client.invalidateQueries({ queryKey: ["works"] });
    },
  });
  const engineValue = (value: string) => (value === "" ? null : Number(value));

  return (
    <details className="panel">
      <summary>
        <h2>Opciones</h2>
      </summary>
      <div className="stack">
      <div className="row">
        <label>
          Idioma original
          <LanguageSelect value={work.source_lang} allowAuto onChange={(source_lang) => update.mutate({ source_lang })} />
        </label>
        <label>
          Traducir a
          <LanguageSelect value={work.target_lang} onChange={(target_lang) => update.mutate({ target_lang })} />
        </label>
        <label>
          Capítulos a precargar
          <input
            type="number"
            min={0}
            max={20}
            value={work.preload_count}
            onChange={(e) => update.mutate({ preload_count: Number(e.target.value) })}
          />
        </label>
      </div>
      <div className="row">
        <label>
          Motor
          <select
            value={work.engine_profile_id ?? ""}
            onChange={(e) => update.mutate({ engine_profile_id: engineValue(e.target.value) })}
          >
            <option value="">El predeterminado</option>
            {engines.data?.map((engine) => (
              <option key={engine.id} value={engine.id}>
                {engine.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Motor de respaldo
          <select
            value={work.fallback_profile_id ?? ""}
            onChange={(e) => update.mutate({ fallback_profile_id: engineValue(e.target.value) })}
          >
            <option value="">Ninguno</option>
            {engines.data?.map((engine) => (
              <option key={engine.id} value={engine.id}>
                {engine.name}
                {engine.is_cloud ? " (nube)" : ""}
              </option>
            ))}
          </select>
        </label>
      </div>
      {work.has_source && (
        <>
          <label className="check">
            <input type="checkbox" checked={work.followed} onChange={(e) => update.mutate({ followed: e.target.checked })} />
            Comprobar capítulos nuevos periódicamente
          </label>
          <label className="check">
            <input
              type="checkbox"
              checked={work.auto_translate_new}
              onChange={(e) => update.mutate({ auto_translate_new: e.target.checked })}
            />
            Traducir automáticamente los capítulos nuevos
          </label>
        </>
      )}
      <ErrorNote error={update.error} />
      </div>
    </details>
  );
}

function WorkTitle({ work }: { work: Work }) {
  const client = useQueryClient();
  const [editing, setEditing] = useState(false);
  const rename = useMutation({
    mutationFn: (translated_title: string | null) => api.patch<Work>(`/works/${work.id}`, { translated_title }),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["work", work.id] });
      client.invalidateQueries({ queryKey: ["works"] });
      setEditing(false);
    },
  });
  const shown = work.translated_title || work.title;

  if (!editing) {
    return (
      <div className="title-line">
        <h1>{shown}</h1>
        <button className="ghost" aria-label="Editar el título" onClick={() => setEditing(true)}>
          Editar
        </button>
      </div>
    );
  }
  const save = (value: string) => {
    const title = value.trim();
    if (title === shown) setEditing(false);
    else rename.mutate(title && title !== work.title ? title : null);
  };
  return (
    <form
      className="row"
      onSubmit={(event) => {
        event.preventDefault();
        save(new FormData(event.currentTarget).get("title") as string);
      }}
    >
      <input name="title" className="title-input" defaultValue={shown} autoFocus aria-label="Título de la novela" />
      <button className="primary" disabled={rename.isPending}>
        Guardar
      </button>
      <button type="button" onClick={() => setEditing(false)}>
        Cancelar
      </button>
      <ErrorNote error={rename.error} />
    </form>
  );
}

export default function WorkDetail() {
  const workId = Number(useParams().workId);
  const navigate = useNavigate();
  const client = useQueryClient();

  const work = useQuery({ queryKey: ["work", workId], queryFn: () => api.get<Work>(`/works/${workId}`) });
  const chapters = useQuery({
    queryKey: ["work", workId, "chapters"],
    queryFn: () => api.get<ChapterRow[]>(`/works/${workId}/chapters`),
  });
  const check = useMutation({ mutationFn: () => api.post(`/works/${workId}/check-updates`) });
  const [editChapters, setEditChapters] = useState(false);
  const editChapter = useMutation({
    mutationFn: ({ id, ...change }: { id: number; number?: number | null; title?: string }) =>
      api.patch(`/chapters/${id}`, change),
    onSuccess: () => client.invalidateQueries({ queryKey: ["work", workId] }),
  });
  const translateTitles = useMutation({ mutationFn: () => api.post(`/works/${workId}/translate-titles`) });
  const retryImport = useMutation({
    mutationFn: () => api.post(`/works/${workId}/retry-import`),
    onSuccess: () => client.invalidateQueries({ queryKey: ["work", workId] }),
  });
  const remove = useMutation({
    mutationFn: () => api.delete(`/works/${workId}`),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["works"] });
      navigate("/");
    },
  });

  if (work.error) return <ErrorNote error={work.error} />;
  if (!work.data) return <p className="muted">Cargando…</p>;
  const data = work.data;
  const firstChapter = chapters.data?.[0]?.id;
  const continueId = data.progress_chapter_id ?? firstChapter;

  return (
    <>
      <Link className="back" to="/">
        ‹ Biblioteca
      </Link>
      <section className="hero">
        <Cover work={data} />
        <div className="hero-info">
          <div>
            <WorkTitle work={data} />
            {data.translated_title && data.translated_title !== data.title && <p className="muted">{data.title}</p>}
            {data.author && <p className="author">{data.author}</p>}
          </div>
          <div className="chips">
            {data.source_host && <span className="chip">{data.source_host}</span>}
            <span className="chip">{plural(data.chapter_count, "capítulo", "capítulos")}</span>
            <span className="chip">{plural(data.translated_count, "traducido", "traducidos")}</span>
            <span className="chip">
              {languageName(data.source_lang)} → {languageName(data.target_lang)}
            </span>
            {data.followed && <span className="chip">Siguiendo</span>}
          </div>
          {data.chapter_count > 0 && <ProgressBar done={data.translated_count} total={data.chapter_count} />}
          {data.description && <p className="description">{data.description}</p>}
        </div>
      </section>
      {data.status === "importing" && <p className="note">Importando la lista de capítulos…</p>}
      {data.status === "failed" && (
        <div className="note error">
          <p>{data.error}</p>
          <button disabled={retryImport.isPending} onClick={() => retryImport.mutate()}>
            Reintentar la importación
          </button>
        </div>
      )}

      <div className="row actions">
        {continueId && (
          <Link className="button primary" to={`/read/${continueId}`}>
            {data.progress_chapter_id ? `Continuar por el capítulo ${data.progress_position}` : "Empezar a leer"}
          </Link>
        )}
        <Link className="button" to={`/works/${workId}/glossary`}>
          Glosario
        </Link>
        {data.chapter_count > 0 && (
          <button disabled={translateTitles.isPending || translateTitles.isSuccess} onClick={() => translateTitles.mutate()}>
            {translateTitles.isSuccess ? "Títulos en la cola" : "Traducir títulos"}
          </button>
        )}
        {data.has_source && (
          <button disabled={check.isPending} onClick={() => check.mutate()}>
            Buscar capítulos nuevos
          </button>
        )}
        <ConfirmButton
          danger
          label="Borrar"
          question="¿Borrar la novela y todas sus traducciones?"
          confirmLabel="Borrar"
          disabled={remove.isPending}
          onConfirm={() => remove.mutate()}
        />
      </div>
      <ErrorNote error={check.error ?? remove.error ?? translateTitles.error ?? retryImport.error} />

      <section className="panel">
        <div className="row between">
          <h2>Capítulos</h2>
          {data.chapter_count > 0 && (
            <button className={editChapters ? "active" : "ghost"} onClick={() => setEditChapters(!editChapters)}>
              {editChapters ? "Hecho" : "Editar capítulos"}
            </button>
          )}
        </div>
        {editChapters && (
          <p className="muted">
            Los cambios se guardan al salir de cada casilla. Al cambiar un número, el capítulo se recoloca; déjalo vacío si no
            tiene (prólogos, extras…). Un título vacío vuelve al traducido.
          </p>
        )}
        <ErrorNote error={editChapter.error} />
        <ul className="chapters">
          {chapters.data?.map((chapter) => (
            <li key={chapter.id} className={chapter.id === data.progress_chapter_id ? "current" : undefined}>
              {editChapters ? (
                <div className="chapter-edit">
                  <input
                    key={`${chapter.id}-${chapter.number}`}
                    type="number"
                    min={0}
                    step="any"
                    defaultValue={chapter.number ?? ""}
                    placeholder="—"
                    aria-label={`Número de ${chapter.title}`}
                    onBlur={(e) => {
                      const value = e.target.value.trim() === "" ? null : Number(e.target.value);
                      if (value !== chapter.number) editChapter.mutate({ id: chapter.id, number: value });
                    }}
                  />
                  <input
                    key={`${chapter.id}-${chapter.title}`}
                    className="title-input"
                    defaultValue={chapter.title}
                    placeholder={chapter.original_title}
                    aria-label={`Título de ${chapter.original_title}`}
                    onBlur={(e) => {
                      const value = e.target.value.trim();
                      if (value !== chapter.title) editChapter.mutate({ id: chapter.id, title: value });
                    }}
                  />
                </div>
              ) : (
              <Link to={`/read/${chapter.id}`}>
                <span className="number">{chapterNumber(chapter)}</span>
                <span className="title">{chapter.title}</span>
                {chapter.is_new && <span className="badge">Nuevo</span>}
                <ChapterState chapter={chapter} />
              </Link>
              )}
            </li>
          ))}
        </ul>
      </section>

      {data.chapter_count > 0 && (
        <>
          <TranslateRange work={data} />
          <Downloads work={data} />
        </>
      )}
      <Options work={data} />
    </>
  );
}
