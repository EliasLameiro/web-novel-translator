const DEFAULT_APP_URL = "http://localhost:8080";
const NEW_WORK = "new";
const MIN_TEXT_CHARS = 100;
const PREVIEW_CHARS = 600;

const $ = (id) => document.getElementById(id);

let appUrl = DEFAULT_APP_URL;
let captured = null;
let lastWorkByHost = {};

function showMessage(text, kind = "") {
  const element = $("message");
  element.textContent = text;
  element.className = `message ${kind}`;
  element.hidden = false;
}

async function apiRequest(path, options) {
  let response;
  try {
    response = await fetch(`${appUrl}/api${path}`, options);
  } catch {
    throw new Error(`No se puede conectar con la app en ${appUrl}. Comprueba que esté en marcha.`);
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(typeof body.detail === "string" ? body.detail : `Error ${response.status}`);
  }
  return response.json();
}

async function extractFromTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  try {
    const [injection] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ["extract.js"] });
    return injection.result;
  } catch {
    throw new Error("El navegador no permite leer esta página.");
  }
}

const siteOf = (hostname) => hostname.toLowerCase().replace(/^(www|m)\./, "");

function fillWorks(allWorks) {
  // Cada web va en su propia novela; las que no tienen web aún pueden recibir capítulos.
  const site = siteOf(captured.host);
  const works = allWorks.filter((work) => !work.source_host || work.source_host === site);
  const select = $("work");
  select.replaceChildren();
  for (const work of works) {
    select.append(new Option(work.translated_title || work.title, work.id));
  }
  select.append(new Option("+ Nueva novela", NEW_WORK));

  const remembered = String(lastWorkByHost[captured.host] ?? "");
  // Solo si sigue siendo de esta web: los ids de novelas borradas se reutilizan.
  select.value = works.some((work) => String(work.id) === remembered && work.source_host === site) ? remembered : NEW_WORK;
  updateNewWorkFields();
}

function updateNewWorkFields() {
  const isNew = $("work").value === NEW_WORK;
  $("new-work-row").hidden = !isNew;
  $("languages").hidden = !isNew;
}

function fillForm() {
  $("work-title").value = captured.pageTitle;
  $("chapter-title").value = captured.chapterTitle;
  const lines = captured.text.split("\n").filter(Boolean).length;
  const origin = captured.usedSelection ? "de tu selección" : "detectados";
  $("stats").textContent = `${lines} párrafos ${origin}.`;
  $("preview").textContent = captured.text.slice(0, PREVIEW_CHARS);
  $("capture").hidden = false;
}

async function load() {
  const stored = await chrome.storage.local.get(["appUrl", "lastWorkByHost"]);
  appUrl = stored.appUrl || DEFAULT_APP_URL;
  lastWorkByHost = stored.lastWorkByHost || {};
  $("app-url").value = appUrl;

  try {
    captured = await extractFromTab();
    if (captured.text.length < MIN_TEXT_CHARS) {
      throw new Error(
        captured.drawnAsImage
          ? "Esta web muestra el texto como imagen para impedir copiarlo, así que no se puede capturar."
          : "No se ha encontrado el texto. Selecciónalo en la página y vuelve a abrir esto.",
      );
    }
    fillWorks(await apiRequest("/works"));
    fillForm();
  } catch (error) {
    showMessage(error.message, "error");
  }
}

async function send(event) {
  event.preventDefault();
  const isNew = $("work").value === NEW_WORK;
  if (isNew && !$("work-title").value.trim()) {
    showMessage("Escribe el título de la novela.", "error");
    return;
  }
  $("send").disabled = true;
  try {
    const result = await apiRequest("/capture", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        work_id: isNew ? null : Number($("work").value),
        work_title: isNew ? $("work-title").value : null,
        chapter_title: $("chapter-title").value,
        text: captured.text,
        url: captured.url,
        source_lang: $("source-lang").value,
        target_lang: $("target-lang").value,
        translate: $("translate").checked,
      }),
    });
    lastWorkByHost[captured.host] = result.work_id;
    await chrome.storage.local.set({ lastWorkByHost });

    showMessage(
      result.updated
        ? `Capítulo ${result.number ?? result.position} actualizado.`
        : `Añadido como capítulo ${result.number ?? result.position}.`,
      "ok",
    );
    $("capture").hidden = true;
    $("open-reader").href = `${appUrl}/read/${result.chapter_id}`;
    $("open-reader").hidden = false;
  } catch (error) {
    showMessage(error.message, "error");
    $("send").disabled = false;
  }
}

async function saveUrl() {
  const value = $("app-url").value.trim().replace(/\/+$/, "");
  let origin;
  try {
    origin = new URL(value);
  } catch {
    showMessage("Esa dirección no es válida.", "error");
    return;
  }
  // Hosts distintos de localhost requieren permiso explícito.
  const granted = await chrome.permissions.request({ origins: [`${origin.protocol}//${origin.hostname}/*`] });
  if (!granted) {
    showMessage("Sin ese permiso la extensión no puede contactar con la app.", "error");
    return;
  }
  await chrome.storage.local.set({ appUrl: value });
  location.reload();
}

$("work").addEventListener("change", updateNewWorkFields);
$("capture").addEventListener("submit", send);
$("save-url").addEventListener("click", saveUrl);
load();
