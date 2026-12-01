import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { api } from "../api/client";
import type { EngineStatus, Work } from "../api/types";
import { Cover, ErrorNote, ProgressBar } from "../components/common";

export default function Library() {
  const works = useQuery({ queryKey: ["works"], queryFn: () => api.get<Work[]>("/works") });
  const status = useQuery({ queryKey: ["status"], queryFn: () => api.get<EngineStatus>("/status"), refetchInterval: 60000 });
  const [filter, setFilter] = useState("");

  const needle = filter.trim().toLowerCase();
  const visible = works.data?.filter(
    (work) => !needle || `${work.title} ${work.translated_title ?? ""} ${work.author ?? ""}`.toLowerCase().includes(needle),
  );
  const count = works.data?.length ?? 0;

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Biblioteca</h1>
          {count > 0 && <p className="muted">{count === 1 ? "1 novela" : `${count} novelas`}</p>}
        </div>
        <div className="row">
          {count > 6 && <input type="search" value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="Buscar…" style={{ width: "14rem" }} />}
          <Link className="button primary" to="/add">
            + Añadir novela
          </Link>
        </div>
      </div>

      {status.data && !status.data.ok && (
        <p className="note warn">
          Motor de traducción no disponible: {status.data.detail}. <Link to="/settings">Revisar ajustes</Link>
        </p>
      )}
      <ErrorNote error={works.error} />

      {works.data?.length === 0 && (
        <div className="empty-state">
          <span className="big">Tu estantería está vacía</span>
          <span>Añade una novela desde una web, un EPUB o pegando el texto.</span>
          <Link className="button primary" to="/add">
            Añadir la primera
          </Link>
        </div>
      )}
      {visible?.length === 0 && count > 0 && <p className="empty">Ninguna novela coincide con «{filter}».</p>}

      <div className="grid">
        {visible?.map((work) => (
          <Link key={work.id} to={`/works/${work.id}`} className="card">
            <div className="cover-wrap">
              <Cover work={work} />
              {work.new_chapters > 0 && <span className="badge">{work.new_chapters} nuevos</span>}
            </div>
            <div className="card-body">
              <strong className="clamp">{work.translated_title || work.title}</strong>
              {work.source_host && <span className="muted">{work.source_host}</span>}
              {work.status === "importing" && <span className="muted">Importando…</span>}
              {work.status === "failed" && <span className="error-text">Error al importar</span>}
              {work.status === "ready" && (
                <>
                  <span className="muted">
                    {work.progress_position ? `Vas por el ${work.progress_position} · ` : ""}
                    {work.chapter_count} caps.
                  </span>
                  <ProgressBar done={work.translated_count} total={work.chapter_count} />
                </>
              )}
            </div>
          </Link>
        ))}
      </div>
    </>
  );
}
