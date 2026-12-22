(function () {
  "use strict";

  const INDEX = window.LB_INDEX || [];
  const ROOT = document.body.dataset.root || "";
  // Words of a natural-language query that say nothing about the benchmark.
  const STOP_WORDS = new Set(
    ("a an and any are best by can data do find for from give good i in is it its me model models " +
     "my of on or perform performs performing show that the to top want what which who with")
      .split(" ")
  );

  function words(text) {
    return text.toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
  }

  // A query word matches an index word it starts, or one that starts it ("captioning" / "caption").
  function matches(entry, tokens) {
    if (!entry._words) entry._words = words(entry.words);
    return tokens.every((t) =>
      entry._words.some((w) => w.startsWith(t) || (w.length >= 4 && t.startsWith(w)))
    );
  }

  function escapeHtml(text) {
    return String(text).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  }

  function row(entry) {
    const modalities = entry.modalities
      .map((m) => `<a class="chip" href="${ROOT}${escapeHtml(m.url)}">${escapeHtml(m.name)}</a>`)
      .join("");
    const best = entry.best;
    const model = best
      ? `<a href="${ROOT}${escapeHtml(best.model_url)}">${escapeHtml(best.model_name)}</a>` +
        `<span class="model-meta">of ${best.models} model${best.models === 1 ? "" : "s"}</span>`
      : '<span class="muted">no results yet</span>';
    const score = best
      ? `${best.score.toFixed(2)}<span class="model-meta">${escapeHtml(best.label)}` +
        `${best.higher_is_better ? "" : ' <span data-tooltip="Lower is better">↓</span>'}</span>`
      : "";
    return (
      "<tr>" +
      `<td><a href="${ROOT}${escapeHtml(entry.url)}"><strong>${escapeHtml(entry.benchmark)}</strong></a>` +
      `<span class="model-meta">${escapeHtml(entry.domain)}</span></td>` +
      `<td><code>${escapeHtml(entry.task)}</code><span class="model-meta">${escapeHtml(entry.task_type)}</span></td>` +
      `<td>${modalities}</td>` +
      `<td>${model}</td>` +
      `<td class="num">${score}</td>` +
      "</tr>"
    );
  }

  function init(form) {
    const results = document.querySelector("[data-results]");
    const body = results.querySelector("tbody");
    const empty = document.querySelector("[data-no-results]");
    const count = form.querySelector("[data-count]");

    const params = new URLSearchParams(window.location.search);
    for (const el of form.elements) {
      if (!el.name || !params.has(el.name)) continue;
      const value = params.get(el.name);
      if (el.tagName === "SELECT" && ![...el.options].some((o) => o.value === value)) continue;
      el.value = value;
    }

    function update() {
      const state = new URLSearchParams();
      for (const el of form.elements) if (el.name && el.value) state.set(el.name, el.value);
      const query = state.toString();
      window.history.replaceState(null, "", query ? `?${query}` : window.location.pathname);

      const tokens = words(form.elements.q.value).filter((t) => !STOP_WORDS.has(t));
      const facets = { modality: form.elements.modality.value, task_type: form.elements.task.value, domain: form.elements.domain.value };
      const active = tokens.length || Object.values(facets).some(Boolean);
      const hits = active
        ? INDEX.filter(
            (entry) =>
              Object.entries(facets).every(([k, v]) => !v || entry.facets[k].includes(v)) &&
              matches(entry, tokens)
          )
        : [];
      body.innerHTML = hits.map(row).join("");
      results.hidden = !hits.length;
      empty.hidden = !active || hits.length > 0;
      const benchmarks = new Set(hits.map((e) => e.url)).size;
      count.textContent = active
        ? `${hits.length} task${hits.length === 1 ? "" : "s"} in ${benchmarks} benchmark${benchmarks === 1 ? "" : "s"}`
        : "";
    }

    form.addEventListener("input", update);
    form.addEventListener("submit", (e) => e.preventDefault());
    update();
  }

  const form = document.querySelector("[data-benchmark-search]");
  if (form) init(form);
})();
