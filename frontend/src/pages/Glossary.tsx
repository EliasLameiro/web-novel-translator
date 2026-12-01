import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useParams } from "react-router";
import { api } from "../api/client";
import type { GlossaryChange, GlossaryTerm } from "../api/types";
import { ErrorNote, plural } from "../components/common";

const CATEGORIES: [string, string][] = [
  ["character", "Personaje"],
  ["place", "Lugar"],
  ["skill", "Habilidad"],
  ["item", "Objeto"],
  ["organization", "Organización"],
  ["title", "Título"],
  ["other", "Otro"],
];

interface Pending {
  term: GlossaryTerm;
  affected: number;
}

function TermRow(props: {
  term: GlossaryTerm;
  onSave: (term: GlossaryTerm, target: string) => void;
  onCategory: (term: GlossaryTerm, category: string) => void;
  onDelete: (term: GlossaryTerm) => void;
}) {
  const { term } = props;
  const [target, setTarget] = useState(term.target);
  const commit = () => {
    if (target.trim() && target.trim() !== term.target) props.onSave(term, target.trim());
  };
  return (
    <tr>
      <td>{term.source}</td>
      <td>
        <input aria-label={`Traducción de ${term.source}`} value={target} onChange={(e) => setTarget(e.target.value)} onBlur={commit} />
      </td>
      <td>
        <select aria-label="Categoría" value={term.category} onChange={(e) => props.onCategory(term, e.target.value)}>
          {CATEGORIES.map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
      </td>
      <td className="muted">{term.origin === "user" ? "Tuyo" : "Auto"}</td>
      <td>
        <button aria-label={`Borrar ${term.source}`} onClick={() => props.onDelete(term)}>
          ✕
        </button>
      </td>
    </tr>
  );
}

export default function Glossary() {
  const workId = Number(useParams().workId);
  const client = useQueryClient();
  const [source, setSource] = useState("");
  const [target, setTarget] = useState("");
  const [filter, setFilter] = useState("");
  const [pending, setPending] = useState<Pending | null>(null);
  const [queued, setQueued] = useState<number | null>(null);

  const terms = useQuery({
    queryKey: ["glossary", workId],
    queryFn: () => api.get<GlossaryTerm[]>(`/works/${workId}/glossary`),
  });
  const refresh = () => client.invalidateQueries({ queryKey: ["glossary", workId] });
  const onChanged = (change: GlossaryChange) => {
    refresh();
    setQueued(null);
    setPending(change.affected > 0 ? change : null);
  };

  const create = useMutation({
    mutationFn: () => api.post<GlossaryChange>(`/works/${workId}/glossary`, { source, target }),
    onSuccess: (change) => {
      setSource("");
      setTarget("");
      onChanged(change);
    },
  });
  const update = useMutation({
    mutationFn: ({ id, change }: { id: number; change: Partial<GlossaryTerm> }) =>
      api.patch<GlossaryChange>(`/works/${workId}/glossary/${id}`, change),
    onSuccess: onChanged,
  });
  const remove = useMutation({
    mutationFn: (id: number) => api.delete(`/works/${workId}/glossary/${id}`),
    onSuccess: refresh,
  });
  const retranslate = useMutation({
    mutationFn: (id: number) => api.post<{ queued: number }>(`/works/${workId}/glossary/${id}/retranslate`),
    onSuccess: (result) => {
      setPending(null);
      setQueued(result.queued);
    },
  });

  const submit = (event: FormEvent) => {
    event.preventDefault();
    create.mutate();
  };

  const needle = filter.trim().toLowerCase();
  const visible = terms.data?.filter(
    (term) => !needle || term.source.toLowerCase().includes(needle) || term.target.toLowerCase().includes(needle),
  );

  return (
    <>
      <Link className="back" to={`/works/${workId}`}>
        ‹ Volver a la novela
      </Link>
      <h1>Glosario</h1>
      <p className="muted">Los términos se detectan al traducir. Lo que corrijas aquí tiene preferencia y no se sobrescribe.</p>

      {pending && (
        <p className="note warn">
          «{pending.term.source}» aparece en {plural(pending.affected, "capítulo ya traducido", "capítulos ya traducidos")}.{" "}
          <button disabled={retranslate.isPending} onClick={() => retranslate.mutate(pending.term.id)}>
            Retraducirlos
          </button>
        </p>
      )}
      {queued !== null && <p className="note">{plural(queued, "capítulo añadido", "capítulos añadidos")} a la cola.</p>}

      <form className="panel row" onSubmit={submit}>
        <label>
          Original
          <input value={source} onChange={(e) => setSource(e.target.value)} />
        </label>
        <label>
          Traducción
          <input value={target} onChange={(e) => setTarget(e.target.value)} />
        </label>
        <button className="primary" disabled={!source.trim() || !target.trim() || create.isPending}>
          Añadir
        </button>
      </form>
      <ErrorNote error={create.error ?? update.error ?? remove.error ?? retranslate.error ?? terms.error} />

      <label className="filter">
        Buscar
        <input value={filter} onChange={(e) => setFilter(e.target.value)} />
      </label>

      {visible?.length === 0 ? (
        <p className="empty">No hay términos.</p>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Original</th>
                <th>Traducción</th>
                <th>Categoría</th>
                <th>Origen</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {visible?.map((term) => (
                <TermRow
                  key={`${term.id}-${term.target}`}
                  term={term}
                  onSave={(item, value) => update.mutate({ id: item.id, change: { target: value } })}
                  onCategory={(item, category) => update.mutate({ id: item.id, change: { category } })}
                  onDelete={(item) => remove.mutate(item.id)}
                />
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
