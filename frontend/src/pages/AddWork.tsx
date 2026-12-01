import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router";
import { api } from "../api/client";
import type { Work } from "../api/types";
import { ErrorNote, LanguageSelect } from "../components/common";
import { usePause } from "../hooks/usePause";

type Mode = "url" | "file" | "text";

export default function AddWork() {
  const [mode, setMode] = useState<Mode>("url");
  const [url, setUrl] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [translateFirst, setTranslateFirst] = useState(0);
  const { paused } = usePause();
  const [sourceLang, setSourceLang] = useState("auto");
  const [targetLang, setTargetLang] = useState("es");
  const navigate = useNavigate();
  const client = useQueryClient();

  const add = useMutation({
    mutationFn: () => {
      const languages = { source_lang: sourceLang, target_lang: targetLang };
      if (mode === "url") return api.post<Work>("/works/from-url", { url, translate_first: translateFirst, ...languages });
      if (mode === "text") return api.post<Work>("/works/from-text", { title, text, ...languages });
      const form = new FormData();
      form.append("file", file!);
      form.append("source_lang", sourceLang);
      form.append("target_lang", targetLang);
      return api.upload<Work>("/works/from-file", form);
    },
    onSuccess: (work) => {
      client.invalidateQueries({ queryKey: ["works"] });
      navigate(`/works/${work.id}`);
    },
  });

  const submit = (event: FormEvent) => {
    event.preventDefault();
    add.mutate();
  };

  const ready = mode === "url" ? url.trim() : mode === "file" ? file : title.trim() && text.trim();

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Añadir novela</h1>
          <p className="muted">Desde la página de una web, un archivo o pegando el texto.</p>
        </div>
      </div>
      <div className="tabs">
        <button className={mode === "url" ? "active" : ""} onClick={() => setMode("url")}>
          Desde una web
        </button>
        <button className={mode === "file" ? "active" : ""} onClick={() => setMode("file")}>
          EPUB o TXT
        </button>
        <button className={mode === "text" ? "active" : ""} onClick={() => setMode("text")}>
          Pegar texto
        </button>
      </div>

      <form className="panel stack" onSubmit={submit}>
        {mode === "url" && (
          <label>
            Página de la novela, con su lista de capítulos
            <input type="url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://…" />
          </label>
        )}
        {mode === "url" && (
          <label>
            Traducir al importar los primeros capítulos
            <input
              type="number"
              min={0}
              max={10000}
              value={translateFirst}
              onChange={(e) => setTranslateFirst(Math.max(0, Math.floor(Number(e.target.value) || 0)))}
            />
            <span className="muted">Con 0 no se traduce nada por adelantado: cada capítulo se traduce al abrirlo.</span>
            {paused && translateFirst > 0 && (
              <span className="note warn">Las traducciones están en pausa: se quedarán en la cola hasta que las reanudes.</span>
            )}
          </label>
        )}
        {mode === "file" && (
          <label>
            Archivo
            <input type="file" accept=".epub,.txt" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          </label>
        )}
        {mode === "text" && (
          <>
            <label>
              Título
              <input value={title} onChange={(e) => setTitle(e.target.value)} />
            </label>
            <label>
              Texto. Se separa solo si tiene encabezados como «Chapter 1», «第1章» o «1화».
              <textarea rows={12} value={text} onChange={(e) => setText(e.target.value)} />
            </label>
          </>
        )}

        <div className="row">
          <label>
            Idioma original
            <LanguageSelect value={sourceLang} onChange={setSourceLang} allowAuto />
          </label>
          <label>
            Traducir a
            <LanguageSelect value={targetLang} onChange={setTargetLang} />
          </label>
        </div>

        <ErrorNote error={add.error} />
        <div>
          <button className="primary" disabled={!ready || add.isPending}>
            {add.isPending ? "Añadiendo…" : "Añadir"}
          </button>
        </div>
      </form>
    </>
  );
}
