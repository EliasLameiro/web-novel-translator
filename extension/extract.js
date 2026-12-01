// Inyectado en la pestaña activa; el valor de la última expresión es el resultado.
(() => {
  const MIN_SELECTION_CHARS = 100;
  // `comment-allowed` marca contenedores de texto con comentarios por párrafo (WebNovel).
  const EXCLUDED =
    'nav, aside, footer, form, script, style, [class*="comment"]:not([class*="comment-allowed"]), [id*="comment"], [class*="recommend"]';
  const TITLE_SELECTOR = '[class*="chapter-title"], [class*="chapter_title"], [class*="cha-tit"], h1, h2, h3';

  const clean = (text) => (text || "").replace(/ /g, " ").trim();

  const isVisible = (element) => {
    const style = getComputedStyle(element);
    return style.display !== "none" && style.visibility !== "hidden" && element.getClientRects().length > 0;
  };

  const isContent = (element) => !element.closest(EXCLUDED) && isVisible(element);

  // Contadores de comentarios o votos dentro de párrafos y títulos (Qidian: `span.review`).
  const COUNTER = '[class*="review"], [class*="count"], [class*="badge"], [class*="vote"]';
  const isCounter = (element) => /^[\d\s.,+kKmM万]*$/.test(element.textContent.trim());

  const textOf = (element) => {
    if (![...element.querySelectorAll(COUNTER)].some(isCounter)) return clean(element.innerText);
    const copy = element.cloneNode(true);
    copy.querySelectorAll(COUNTER).forEach((counter) => isCounter(counter) && counter.remove());
    copy.querySelectorAll("br").forEach((br) => br.replaceWith("\n"));
    return clean(copy.textContent);
  };

  const directTextLength = (element) =>
    [...element.childNodes]
      .filter((node) => node.nodeType === Node.TEXT_NODE)
      .reduce((total, node) => total + clean(node.textContent).length, 0);

  const ANCESTOR_LEVELS = 6;
  const MIN_PARAGRAPHS = 3;

  // Caracteres en pantalla: parte visible del elemento por su longitud.
  const visibleChars = (element, length) => {
    const rect = element.getBoundingClientRect();
    if (rect.height <= 0) return 0;
    const visible = Math.max(0, Math.min(rect.bottom, innerHeight) - Math.max(rect.top, 0));
    return (length * visible) / rect.height;
  };

  // Cada párrafo cuenta para varios ancestros: hay webs que envuelven cada <p> en uno o más <div>.
  function findContainer() {
    const candidates = new Map();
    const add = (element, length, part) => {
      if (!element || element === document.body || element === document.documentElement) return false;
      const entry = candidates.get(element) ?? { element, length: 0, parts: 0, onScreen: 0, block: false };
      entry.length += length;
      entry.parts += 1;
      entry.onScreen += visibleChars(part, length);
      candidates.set(element, entry);
      return true;
    };
    for (const paragraph of document.querySelectorAll("p")) {
      if (!isContent(paragraph)) continue;
      const length = textOf(paragraph).length;
      if (!length) continue;
      let ancestor = paragraph.parentElement;
      for (let level = 0; level < ANCESTOR_LEVELS && add(ancestor, length, paragraph); level++) {
        ancestor = ancestor.parentElement;
      }
    }
    // Párrafos separados con <br> en un único bloque.
    for (const block of document.querySelectorAll("div, article, section, td")) {
      const length = directTextLength(block);
      if (length > 200 && isContent(block) && add(block, length, block)) candidates.get(block).block = true;
    }
    return pickOnScreen([...candidates.values()].filter((c) => c.parts >= MIN_PARAGRAPHS || c.block));
  }

  // El contenedor más interior que cubre al menos la mitad del texto en pantalla.
  // Con scroll infinito separa el capítulo visible de los demás cargados.
  function pickOnScreen(candidates) {
    if (!candidates.length) return null;
    const maxOnScreen = Math.max(...candidates.map((c) => c.onScreen));
    let chosen;
    if (maxOnScreen === 0) {
      chosen = [...candidates].sort((a, b) => b.length - a.length)[0];
    } else {
      const pool = candidates.filter((c) => c.onScreen >= maxOnScreen * 0.5);
      const innermost = pool.filter((c) => !pool.some((other) => other !== c && c.element.contains(other.element)));
      innermost.sort((a, b) => b.onScreen - a.onScreen || b.length - a.length);
      chosen = innermost[0];
    }
    // Un envoltorio con botones puede ganar; se baja al interior si casi todo el texto está ahí.
    for (;;) {
      const inner = candidates
        .filter((c) => c !== chosen && chosen.element.contains(c.element) && c.length >= chosen.length * 0.8)
        .sort((a, b) => b.length - a.length)[0];
      if (!inner) return chosen.element;
      chosen = inner;
    }
  }

  function readContainer(container) {
    const paragraphs = [...container.querySelectorAll("p")]
      .filter(isContent)
      .map(textOf)
      .filter(Boolean);
    const text = clean(container.innerText);
    const fromParagraphs = paragraphs.join("\n");
    // Si los <p> no cubren la mayor parte del texto, se usa el bloque completo.
    return fromParagraphs.length >= text.length * 0.6 ? fromParagraphs : text;
  }

  // El encabezado más cercano por encima del texto; el primero de la página no siempre es el del capítulo.
  function findChapterTitle(container) {
    const headings = [...document.querySelectorAll(TITLE_SELECTOR)].filter(
      (element) => isVisible(element) && clean(element.innerText),
    );
    const start = container?.querySelector("p") ?? container;
    const above = start
      ? headings.filter(
          (element) =>
            !element.contains(start) && element.compareDocumentPosition(start) & Node.DOCUMENT_POSITION_FOLLOWING,
        )
      : [];
    const heading = above.at(-1) ?? headings[0];
    if (!heading) return clean(document.title);
    // Un encabezado interior es la versión limpia (WebNovel añade contadores a `cha-tit`).
    const inner = [...heading.querySelectorAll("h1, h2, h3")].find(
      (element) => isVisible(element) && clean(element.innerText),
    );
    return textOf(inner ?? heading).split("\n")[0];
  }

  // WebNovel no siempre actualiza la URL al cargar capítulos nuevos; el id está en `j_chapter_<id>`.
  function chapterUrl(container) {
    const block = container?.closest('[class*="j_chapter_"]');
    const id = block?.className.match(/j_chapter_(\d+)/)?.[1];
    if (!id || !location.hostname.includes("webnovel.com")) return location.href;
    const url = new URL(location.href);
    url.pathname = url.pathname.replace(/\d+(\/?)$/, `${id}$1`);
    url.hash = "";
    return url.href;
  }

  const selection = clean(window.getSelection()?.toString());
  const usedSelection = selection.length >= MIN_SELECTION_CHARS;
  const container = usedSelection ? null : findContainer();

  return {
    url: chapterUrl(container),
    host: location.hostname,
    pageTitle: clean(document.title),
    chapterTitle: findChapterTitle(container).slice(0, 500),
    text: usedSelection ? selection : container ? readContainer(container) : "",
    usedSelection,
    // Webs que pintan el texto en <canvas> como protección anticopia (Munpia).
    drawnAsImage: !container && !usedSelection && document.querySelectorAll("canvas").length >= 3,
  };
})();
