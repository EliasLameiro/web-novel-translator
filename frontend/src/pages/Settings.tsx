import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api } from "../api/client";
import type { Credential, Engine, EngineStatus } from "../api/types";
import { ErrorNote } from "../components/common";

const KIND_LABELS: Record<Engine["kind"], string> = {
  ollama: "Ollama (local)",
  gemini: "Google Gemini",
  openai_compatible: "Compatible con OpenAI (OpenRouter, DeepSeek…)",
};

function OllamaModel({ engine }: { engine: Engine }) {
  const client = useQueryClient();
  const models = useQuery({
    queryKey: ["ollama-models"],
    queryFn: () => api.get<{ models: string[] }>("/engines/ollama/models"),
  });
  const update = useMutation({
    mutationFn: (model: string) => api.patch(`/engines/${engine.id}`, { model }),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["engines"] });
      client.invalidateQueries({ queryKey: ["status"] });
    },
  });
  const options = [...new Set([engine.model, ...(models.data?.models ?? [])])];
  return (
    <label>
      Modelo
      <select value={engine.model} onChange={(e) => update.mutate(e.target.value)}>
        {options.map((model) => (
          <option key={model} value={model}>
            {model}
          </option>
        ))}
      </select>
    </label>
  );
}

function EngineCard({ engine }: { engine: Engine }) {
  const client = useQueryClient();
  const refresh = () => {
    client.invalidateQueries({ queryKey: ["engines"] });
    client.invalidateQueries({ queryKey: ["status"] });
  };
  const test = useMutation({ mutationFn: () => api.post<{ ok: boolean; detail: string }>(`/engines/${engine.id}/test`) });
  const makeDefault = useMutation({ mutationFn: () => api.post(`/engines/${engine.id}/default`), onSuccess: refresh });
  const remove = useMutation({ mutationFn: () => api.delete(`/engines/${engine.id}`), onSuccess: refresh });
  return (
    <li className="panel stack">
      <div className="row between">
        <div>
          <strong>{engine.name}</strong> {engine.is_default && <span className="badge">Predeterminado</span>}
          <div className="muted">
            {KIND_LABELS[engine.kind]}
            {engine.kind !== "ollama" && ` · ${engine.model}`}
          </div>
        </div>
        <div className="row">
          <button disabled={test.isPending} onClick={() => test.mutate()}>
            Probar
          </button>
          {!engine.is_default && <button onClick={() => makeDefault.mutate()}>Usar por defecto</button>}
          {!engine.is_default && (
            <button className="danger" onClick={() => remove.mutate()}>
              Borrar
            </button>
          )}
        </div>
      </div>
      {engine.kind === "ollama" && <OllamaModel engine={engine} />}
      {test.data && <p className={test.data.ok ? "note" : "note error"}>{test.data.detail}</p>}
      <ErrorNote error={test.error ?? makeDefault.error ?? remove.error} />
    </li>
  );
}

function AddEngine() {
  const client = useQueryClient();
  const [name, setName] = useState("");
  const [kind, setKind] = useState<Engine["kind"]>("gemini");
  const [model, setModel] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [apiKey, setApiKey] = useState("");
  const create = useMutation({
    mutationFn: () => api.post("/engines", { name, kind, model, base_url: baseUrl || null, api_key: apiKey || null }),
    onSuccess: () => {
      setName("");
      setModel("");
      setBaseUrl("");
      setApiKey("");
      client.invalidateQueries({ queryKey: ["engines"] });
    },
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    create.mutate();
  };
  return (
    <form className="panel stack" onSubmit={submit}>
      <h3>Añadir motor</h3>
      <p className="muted">Los planes gratuitos en la nube pueden usar el texto enviado para entrenar sus modelos.</p>
      <div className="row">
        <label>
          Nombre
          <input value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <label>
          Tipo
          <select value={kind} onChange={(e) => setKind(e.target.value as Engine["kind"])}>
            {Object.entries(KIND_LABELS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div className="row">
        <label>
          Modelo
          <input value={model} onChange={(e) => setModel(e.target.value)} />
        </label>
        {kind !== "gemini" && (
          <label>
            URL base (opcional)
            <input value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} />
          </label>
        )}
        {kind !== "ollama" && (
          <label>
            API key
            <input type="password" autoComplete="off" value={apiKey} onChange={(e) => setApiKey(e.target.value)} />
          </label>
        )}
      </div>
      <ErrorNote error={create.error} />
      <div>
        <button className="primary" disabled={!name.trim() || !model.trim() || create.isPending}>
          Añadir motor
        </button>
      </div>
    </form>
  );
}

function Credentials() {
  const client = useQueryClient();
  const [domain, setDomain] = useState("");
  const [cookies, setCookies] = useState("");
  const list = useQuery({ queryKey: ["credentials"], queryFn: () => api.get<Credential[]>("/credentials") });
  const refresh = () => client.invalidateQueries({ queryKey: ["credentials"] });
  const save = useMutation({
    mutationFn: () => api.put("/credentials", { domain, cookies }),
    onSuccess: () => {
      setDomain("");
      setCookies("");
      refresh();
    },
  });
  const remove = useMutation({ mutationFn: (id: number) => api.delete(`/credentials/${id}`), onSuccess: refresh });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    save.mutate();
  };
  return (
    <section className="panel stack">
      <h2>Cuentas de webs (opcional)</h2>
      <p className="muted">
        Sin cuenta solo se leen capítulos públicos. Con las cookies de tu sesión, la aplicación accede a lo que esa cuenta ya puede ver. Se guardan
        cifradas y no se pueden volver a consultar.
      </p>
      {!!list.data?.length && (
      <ul className="plain">
        {list.data.map((credential) => (
          <li key={credential.id} className="row between">
            <span>{credential.domain}</span>
            <button className="danger" onClick={() => remove.mutate(credential.id)}>
              Quitar
            </button>
          </li>
        ))}
      </ul>
      )}
      <form className="stack" onSubmit={submit}>
        <label>
          Dominio
          <input value={domain} onChange={(e) => setDomain(e.target.value)} placeholder="novelpia.com" />
        </label>
        <label>
          Cookies (cabecera «a=b; c=d» o JSON exportado)
          <textarea rows={3} autoComplete="off" value={cookies} onChange={(e) => setCookies(e.target.value)} />
        </label>
        <ErrorNote error={save.error ?? remove.error ?? list.error} />
        <div>
          <button className="primary" disabled={!domain.trim() || !cookies.trim() || save.isPending}>
            Guardar cuenta
          </button>
        </div>
      </form>
    </section>
  );
}

function General() {
  const client = useQueryClient();
  const settings = useQuery({
    queryKey: ["settings"],
    queryFn: () => api.get<{ check_interval_hours: number }>("/settings"),
  });
  const save = useMutation({
    mutationFn: (hours: number) => api.put("/settings", { check_interval_hours: hours }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["settings"] }),
  });
  if (!settings.data) return null;
  return (
    <section className="panel stack">
      <h2>Capítulos nuevos</h2>
      <label>
        Comprobar las novelas seguidas cada (horas)
        <input
          key={settings.data.check_interval_hours}
          type="number"
          min={0.5}
          max={168}
          step={0.5}
          defaultValue={settings.data.check_interval_hours}
          onBlur={(e) => save.mutate(Number(e.target.value))}
        />
      </label>
      <ErrorNote error={save.error} />
    </section>
  );
}

export default function Settings() {
  const engines = useQuery({ queryKey: ["engines"], queryFn: () => api.get<Engine[]>("/engines") });
  const status = useQuery({ queryKey: ["status"], queryFn: () => api.get<EngineStatus>("/status") });
  return (
    <>
      <h1>Ajustes</h1>
      {status.data && <p className={status.data.ok ? "note" : "note warn"}>{status.data.detail}</p>}
      <h2 style={{ marginTop: "1.5rem" }}>Motores de traducción</h2>
      <ErrorNote error={engines.error} />
      <ul className="plain stack">
        {engines.data?.map((engine) => (
          <EngineCard key={engine.id} engine={engine} />
        ))}
      </ul>
      <AddEngine />
      <General />
      <Credentials />
    </>
  );
}
