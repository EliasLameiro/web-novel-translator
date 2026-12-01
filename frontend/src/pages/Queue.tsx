import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";
import { api } from "../api/client";
import type { Job } from "../api/types";
import { ConfirmButton, ErrorNote, ProgressBar, plural } from "../components/common";
import { usePause } from "../hooks/usePause";

const TYPE_LABELS: Record<string, string> = {
  translate_chapter: "Traducir",
  translate_titles: "Traducir títulos",
  import_work: "Importar",
  check_updates: "Buscar novedades",
};
const STATUS_LABELS: Record<Job["status"], string> = {
  queued: "En cola",
  running: "En curso",
  done: "Hecho",
  failed: "Error",
  cancelled: "Cancelado",
};
const isActive = (job: Job) => job.status === "queued" || job.status === "running";
const isFinished = (job: Job) => job.status === "done" || job.status === "cancelled";

interface Group {
  workId: number | null;
  title: string;
  jobs: Job[];
}

/** Por novela, con las que tienen trabajos activos primero. */
function groupByWork(jobs: Job[]): Group[] {
  const groups = new Map<number | null, Group>();
  for (const job of jobs) {
    const group = groups.get(job.work_id) ?? { workId: job.work_id, title: job.work_title ?? "Sin novela", jobs: [] };
    group.jobs.push(job);
    groups.set(job.work_id, group);
  }
  return [...groups.values()].sort((a, b) => Number(b.jobs.some(isActive)) - Number(a.jobs.some(isActive)));
}

function JobItem({ job, onCancel, onRetry }: { job: Job; onCancel: () => void; onRetry: () => void }) {
  return (
    <li className="panel">
      <div className="row between">
        <div>
          <strong>{TYPE_LABELS[job.type] ?? job.type}</strong>
          {job.chapter_title && <div className="muted">{job.chapter_title}</div>}
        </div>
        <div className="row">
          <span className={`state ${job.status}`}>
            <span className="dot" />
            {STATUS_LABELS[job.status]}
          </span>
          {isActive(job) && <button onClick={onCancel}>Cancelar</button>}
          {(job.status === "failed" || job.status === "cancelled") && <button onClick={onRetry}>Reintentar</button>}
        </div>
      </div>
      {job.status === "running" && job.progress_total > 0 && <ProgressBar done={job.progress_done} total={job.progress_total} />}
      {job.error && <p className={job.status === "failed" ? "note error" : "note warn"}>{job.error}</p>}
    </li>
  );
}

export default function Queue() {
  const client = useQueryClient();
  const jobs = useQuery({ queryKey: ["jobs"], queryFn: () => api.get<Job[]>("/jobs") });
  const refresh = () => client.invalidateQueries({ queryKey: ["jobs"] });
  const cancel = useMutation({ mutationFn: (id: number) => api.post(`/jobs/${id}/cancel`), onSuccess: refresh });
  const retry = useMutation({ mutationFn: (id: number) => api.post(`/jobs/${id}/retry`), onSuccess: refresh });
  const clear = useMutation({ mutationFn: () => api.delete("/jobs/finished"), onSuccess: refresh });
  const cancelAll = useMutation({ mutationFn: () => api.post("/jobs/cancel-translations"), onSuccess: refresh });
  const { paused, toggle } = usePause();
  const activeTranslations = jobs.data?.filter((job) => job.type === "translate_chapter" && isActive(job)).length ?? 0;
  const item = (job: Job) => (
    <JobItem key={job.id} job={job} onCancel={() => cancel.mutate(job.id)} onRetry={() => retry.mutate(job.id)} />
  );

  return (
    <>
      <div className="page-head">
        <h1>Cola de trabajos</h1>
        <div className="row">
          <button className={paused ? "primary" : ""} disabled={toggle.isPending} onClick={() => toggle.mutate(!paused)}>
            {paused ? "Reanudar traducciones" : "Pausar traducciones"}
          </button>
          <ConfirmButton
            label="Cancelar todas las traducciones"
            question={`¿Cancelar ${plural(activeTranslations, "traducción pendiente", "traducciones pendientes")}? Lo ya traducido se conserva.`}
            disabled={activeTranslations === 0 || cancelAll.isPending}
            onConfirm={() => cancelAll.mutate()}
          />
          <button onClick={() => clear.mutate()}>Limpiar terminados</button>
        </div>
      </div>
      {paused && (
        <p className="note warn">
          Traducciones en pausa: no se empieza ninguna nueva y la que estaba en curso vuelve a la cola sin perder lo hecho.
        </p>
      )}
      <ErrorNote error={jobs.error ?? cancel.error ?? retry.error ?? clear.error ?? cancelAll.error ?? toggle.error} />
      {jobs.data?.length === 0 && <p className="empty">No hay trabajos.</p>}
      {jobs.data &&
        groupByWork(jobs.data).map((group) => {
          // En el orden en que se ejecutarán: primero el que está en curso.
          const active = group.jobs
            .filter(isActive)
            .sort(
              (a, b) =>
                Number(b.status === "running") - Number(a.status === "running") || a.priority - b.priority || a.id - b.id,
            );
          const finished = group.jobs.filter(isFinished);
          const failed = group.jobs.filter((job) => job.status === "failed");
          return (
            <section key={group.workId ?? "none"}>
              <div className="work-group">
                <h2>{group.workId ? <Link to={`/works/${group.workId}`}>{group.title}</Link> : group.title}</h2>
                <span className="muted">
                  {[
                    active.length && plural(active.length, "pendiente", "pendientes"),
                    failed.length && plural(failed.length, "error", "errores"),
                    finished.length && plural(finished.length, "terminado", "terminados"),
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </span>
              </div>
              <ul className="jobs">{[...active, ...failed].map(item)}</ul>
              {finished.length > 0 && (
                <details>
                  <summary className="muted">Ver {plural(finished.length, "terminado", "terminados")}</summary>
                  <ul className="jobs">{finished.map(item)}</ul>
                </details>
              )}
            </section>
          );
        })}
    </>
  );
}
