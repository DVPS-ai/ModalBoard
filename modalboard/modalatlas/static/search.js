(function () {
  "use strict";

  const INDEX = window.ATLAS_INDEX || [];
  const ROOT = document.body.dataset.root || "";
  const byId = new Map(INDEX.map((r) => [r.id, r]));
  const TYPE_LABELS = {
    descriptor: "Descriptor",
    modality: "Modality",
    model: "Model",
  };

  function haystack(record) {
    if (!record._text) {
      record._text = [record.name, record.id, record.description, ...(record.keywords || [])]
        .join(" ")
        .toLowerCase();
    }
    return record._text;
  }

  function tokenize(query) {
    return query.toLowerCase().split(/\s+/).filter(Boolean);
  }

  function matchesText(record, tokens) {
    const text = haystack(record);
    return tokens.every((t) => text.includes(t));
  }

  function score(record, tokens) {
    const name = record.name.toLowerCase();
    let s = 0;
    for (const t of tokens) {
      if (name === t) s += 10;
      else if (name.startsWith(t)) s += 5;
      else if (name.includes(t)) s += 3;
      else if (record.id.toLowerCase().includes(t)) s += 2;
      else s += 1;
    }
    return s;
  }

  function escapeHtml(text) {
    return text.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  }

  function highlight(text, tokens) {
    if (!tokens.length) return escapeHtml(text || "");
    const pattern = tokens.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|");
    return (text || "")
      .split(new RegExp(`(${pattern})`, "gi"))
      .map((part, i) => (i % 2 ? `<mark>${escapeHtml(part)}</mark>` : escapeHtml(part)))
      .join("");
  }

  // ---- Form state <-> URL query string ---------------------------------------- //

  function restoreState(form) {
    const params = new URLSearchParams(window.location.search);
    for (const el of form.elements) {
      if (!el.name || !params.has(el.name)) continue;
      const value = params.get(el.name);
      if (el.tagName === "SELECT" && ![...el.options].some((o) => o.value === value)) continue;
      el.value = value;
    }
  }

  function saveState(form) {
    const params = new URLSearchParams();
    for (const el of form.elements) {
      if (!el.name || !el.value) continue;
      if (el.name === "direction" && el.value === "any") continue;
      params.set(el.name, el.value);
    }
    const query = params.toString();
    const url = window.location.pathname + (query ? `?${query}` : "") + window.location.hash;
    window.history.replaceState(null, "", url);
  }

  function readFilters(form) {
    const values = {};
    for (const el of form.elements) {
      if (el.name) values[el.name] = el.value.trim();
    }
    return values;
  }

  // ---- Filterable lists (descriptors, modalities, models, schema) ------------- //

  function facetConstraints(values) {
    const constraints = [];
    for (const [name, value] of Object.entries(values)) {
      if (!value || name === "q" || name === "direction") continue;
      const key = name === "modality" ? `modality_${values.direction || "any"}` : name;
      constraints.push([key, value]);
    }
    return constraints;
  }

  function highlightModalities(rows, values) {
    const selected = byId.get(values.modality);
    const lineage = new Set(selected ? selected.facets.broader : []);
    const direction = values.direction || "any";
    for (const row of rows) {
      for (const chip of row.querySelectorAll(".chip[data-mid]")) {
        const cell = chip.closest("[data-direction]");
        const relevant = direction === "any" || (cell && cell.dataset.direction === direction);
        chip.classList.toggle("match", relevant && lineage.has(chip.dataset.mid));
      }
    }
  }

  function setupListFilter(form) {
    const rows = [...document.querySelectorAll("[data-list] > tr[data-id]")];
    const count = form.querySelector("[data-count]");
    const empty = document.querySelector("[data-empty]");
    const list = document.querySelector("[data-list]");
    const collapsible = rows.some((row) => row.querySelector("[data-toggle]"));
    const expanded = new Set();

    // Ancestors of a modality row, nearest first (facets.broader starts with the row itself).
    function ancestorsOf(record) {
      return (record.facets.broader || []).slice(1);
    }

    function apply() {
      const values = readFilters(form);
      const tokens = tokenize(values.q || "");
      const constraints = facetConstraints(values);
      const filtering = tokens.length > 0 || constraints.length > 0;
      let matched = 0;
      let shown = 0;
      for (const row of rows) {
        const record = byId.get(row.dataset.id);
        const matches =
          !!record &&
          matchesText(record, tokens) &&
          constraints.every(([key, value]) => (record.facets[key] || []).includes(value));
        const reachable =
          !collapsible || filtering || ancestorsOf(record).every((a) => expanded.has(a));
        row.hidden = !(matches && reachable);
        if (matches) matched += 1;
        if (!row.hidden) shown += 1;
      }
      if (list) list.classList.toggle("filtering", collapsible && filtering);
      if (count) {
        count.textContent = collapsible && !filtering ? "" : `${matched} of ${rows.length}`;
      }
      if (empty) empty.hidden = shown > 0;
      highlightModalities(rows, values);
      saveState(form);
    }

    function setExpanded(row, open) {
      const toggle = row.querySelector("[data-toggle]");
      if (!toggle) return;
      toggle.setAttribute("aria-expanded", String(open));
      if (open) expanded.add(row.dataset.id);
      else expanded.delete(row.dataset.id);
    }

    if (collapsible) {
      list.addEventListener("click", (e) => {
        const toggle = e.target.closest("[data-toggle]");
        if (!toggle) return;
        const row = toggle.closest("tr");
        const open = !expanded.has(row.dataset.id);
        setExpanded(row, open);
        if (!open) {
          // Collapsing a modality also collapses everything below it.
          for (const other of rows) {
            const record = byId.get(other.dataset.id);
            if (record && ancestorsOf(record).includes(row.dataset.id)) setExpanded(other, false);
          }
        }
        apply();
      });
      form.querySelector("[data-expand-all]")?.addEventListener("click", () => {
        rows.forEach((row) => setExpanded(row, true));
        apply();
      });
      form.querySelector("[data-collapse-all]")?.addEventListener("click", () => {
        rows.forEach((row) => setExpanded(row, false));
        apply();
      });
    }

    restoreState(form);
    form.addEventListener("input", apply);
    form.addEventListener("change", apply);
    form.addEventListener("submit", (e) => e.preventDefault());
    apply();
  }

  // ---- Global search (overview page) ----------------------------------------- //

  function setupGlobalSearch(form) {
    const list = document.querySelector("[data-results]");
    const MAX_RESULTS = 50;

    function apply() {
      const values = readFilters(form);
      const tokens = tokenize(values.q || "");
      list.innerHTML = "";
      if (!tokens.length && !values.type) {
        saveState(form);
        return;
      }
      const results = INDEX.filter((r) => (!values.type || r.type === values.type) && matchesText(r, tokens))
        .map((r) => [score(r, tokens), r])
        .sort((a, b) => b[0] - a[0] || a[1].name.localeCompare(b[1].name))
        .slice(0, MAX_RESULTS);
      if (!results.length) {
        list.innerHTML = '<li class="empty">No results.</li>';
      }
      for (const [, r] of results) {
        const li = document.createElement("li");
        li.innerHTML =
          `<span class="badge type">${TYPE_LABELS[r.type] || r.type}</span>` +
          `<a href="${ROOT}${r.url}">${highlight(r.name, tokens)}</a> ` +
          `<code class="muted">${highlight(r.id, tokens)}</code>` +
          (r.description ? `<p>${highlight(r.description, tokens)}</p>` : "");
        list.appendChild(li);
      }
      saveState(form);
    }

    restoreState(form);
    form.addEventListener("input", apply);
    form.addEventListener("change", apply);
    form.addEventListener("submit", (e) => e.preventDefault());
    apply();
  }

  document.querySelectorAll("form[data-list-filter]").forEach(setupListFilter);
  document.querySelectorAll("form[data-global-search]").forEach(setupGlobalSearch);
})();
