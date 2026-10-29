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
      if (el.type === "checkbox") {
        el.checked = value === el.value;
        continue;
      }
      if (el.tagName === "SELECT" && ![...el.options].some((o) => o.value === value)) continue;
      el.value = value;
    }
  }

  // Checkboxes are saved only when they differ from their default, as `value` or "no".
  function saveState(form) {
    const params = new URLSearchParams();
    for (const el of form.elements) {
      if (!el.name) continue;
      if (el.type === "checkbox") {
        if (el.checked !== el.defaultChecked) params.set(el.name, el.checked ? el.value : "no");
      } else if (el.value) {
        params.set(el.name, el.value);
      }
    }
    const query = params.toString();
    const url = window.location.pathname + (query ? `?${query}` : "") + window.location.hash;
    window.history.replaceState(null, "", url);
  }

  function readFilters(form) {
    const values = {};
    for (const el of form.elements) {
      if (!el.name) continue;
      values[el.name] = el.type === "checkbox" ? (el.checked ? el.value : "") : el.value.trim();
    }
    return values;
  }

  // ---- Filterable lists (descriptors, modalities, models, schema) ------------- //

  // Multi-valued fields (`data-multi`) hold comma-separated ids, all of which must match.
  function splitMulti(value) {
    return value ? value.split(",").filter(Boolean) : [];
  }

  // A selected modality, plus its alternate forms when "Consider alternate forms" is on.
  function acceptedModalities(mid, values) {
    const alternates = values.alternates ? byId.get(mid)?.facets.alternate_forms || [] : [];
    return [mid, ...alternates];
  }

  // Each constraint is [facet, accepted values]: the facet must include one of them.
  // Fields marked `data-option` tune other constraints and are not facets themselves.
  function facetConstraints(form, values) {
    const constraints = [];
    for (const [name, value] of Object.entries(values)) {
      const el = form.elements[name];
      if (!value || name === "q" || el?.dataset.option !== undefined) continue;
      if (el?.dataset.multi === undefined) {
        constraints.push([name, [value]]);
        continue;
      }
      // `input` includes the narrower modalities of the declared ones, `input_declared` does not.
      const key = values.broader ? name : `${name}_declared`;
      for (const v of splitMulti(value)) constraints.push([key, acceptedModalities(v, values)]);
    }
    return constraints;
  }

  function highlightModalities(rows, values) {
    const lineages = {};
    for (const direction of ["input", "output"]) {
      lineages[direction] = new Set(
        splitMulti(values[direction])
          .flatMap((mid) => acceptedModalities(mid, values))
          .flatMap((mid) => (values.broader ? byId.get(mid)?.facets.broader || [] : [mid])),
      );
    }
    for (const row of rows) {
      for (const chip of row.querySelectorAll(".chip[data-mid]")) {
        const lineage = lineages[chip.closest("[data-direction]")?.dataset.direction];
        chip.classList.toggle("match", !!lineage && lineage.has(chip.dataset.mid));
      }
    }
  }

  // ---- Modality picker (searchable multi-select) ------------------------------ //

  const MAX_SUGGESTIONS = 20;
  const MODALITIES = INDEX.filter((r) => r.type === "modality");

  // Name, id and broader modality names, so that e.g. "image" also suggests RGB Image.
  function modalityText(record) {
    if (!record._pickerText) {
      const ancestors = record.facets.broader.slice(1).map((a) => byId.get(a)?.name || a);
      record._pickerText = [record.name, record.id, ...ancestors].join(" ").toLowerCase();
    }
    return record._pickerText;
  }

  function modalityPath(record) {
    return record.facets.broader
      .slice(1)
      .reverse()
      .map((a) => byId.get(a)?.name || a)
      .join(" › ");
  }

  function setupModalityPicker(picker) {
    const hidden = picker.querySelector("input[type=hidden]");
    const search = picker.querySelector("[role=combobox]");
    const group = document.getElementById(picker.dataset.picked);
    const selectedList = group.querySelector("[data-chips]");
    const pickedRow = group.closest("[data-picked-row]");
    const listbox = picker.querySelector("[data-suggestions]");
    let selected = splitMulti(hidden.value).filter((mid) => byId.get(mid)?.type === "modality");
    let suggestions = [];
    let active = -1;

    function commit() {
      hidden.value = selected.join(",");
      renderSelected();
      hidden.dispatchEvent(new Event("change", { bubbles: true }));
    }

    function renderSelected() {
      selectedList.innerHTML = "";
      for (const mid of selected) {
        const record = byId.get(mid);
        const chip = document.createElement("span");
        chip.className = "chip picked";
        const link = document.createElement("a");
        link.href = ROOT + record.url;
        link.title = record.id;
        link.textContent = record.name;
        chip.appendChild(link);
        const remove = document.createElement("button");
        remove.type = "button";
        remove.className = "chip-remove";
        remove.setAttribute("aria-label", `Remove ${record.name}`);
        remove.textContent = "×";
        remove.addEventListener("click", () => {
          selected = selected.filter((m) => m !== mid);
          commit();
          search.focus();
        });
        chip.appendChild(remove);
        selectedList.appendChild(chip);
      }
      group.hidden = !selected.length;
      pickedRow.hidden = [...pickedRow.querySelectorAll(".picked-group")].every((g) => g.hidden);
    }

    function close() {
      listbox.hidden = true;
      search.setAttribute("aria-expanded", "false");
      search.removeAttribute("aria-activedescendant");
      active = -1;
    }

    function setActive(i) {
      active = i;
      [...listbox.children].forEach((li, j) => li.setAttribute("aria-selected", String(j === i)));
      const li = listbox.children[i];
      if (li && li.id) {
        search.setAttribute("aria-activedescendant", li.id);
        li.scrollIntoView({ block: "nearest" });
      } else {
        search.removeAttribute("aria-activedescendant");
      }
    }

    function open() {
      const tokens = tokenize(search.value);
      const candidates = MODALITIES.filter(
        (r) => !selected.includes(r.id) && tokens.every((t) => modalityText(r).includes(t)),
      );
      const ranked = tokens.length
        ? candidates
            .map((r) => [score(r, tokens), r])
            .sort((a, b) => b[0] - a[0] || a[1].name.localeCompare(b[1].name))
            .map(([, r]) => r)
        : candidates;
      suggestions = ranked.slice(0, MAX_SUGGESTIONS);
      listbox.innerHTML = "";
      suggestions.forEach((r, i) => {
        const li = document.createElement("li");
        li.id = `${listbox.id}-${i}`;
        li.setAttribute("role", "option");
        const path = modalityPath(r);
        li.innerHTML =
          `<span>${highlight(r.name, tokens)}</span>` +
          (path ? ` <span class="muted">${escapeHtml(path)}</span>` : "");
        li.addEventListener("mousedown", (e) => {
          e.preventDefault();
          choose(i);
        });
        listbox.appendChild(li);
      });
      if (!suggestions.length) {
        const li = document.createElement("li");
        li.className = "empty";
        li.textContent = "No matching modalities.";
        listbox.appendChild(li);
      } else if (ranked.length > suggestions.length) {
        const li = document.createElement("li");
        li.className = "muted more";
        li.textContent = `${ranked.length - suggestions.length} more, refine the search…`;
        listbox.appendChild(li);
      }
      listbox.hidden = false;
      search.setAttribute("aria-expanded", "true");
      setActive(tokens.length && suggestions.length ? 0 : -1);
    }

    function choose(i) {
      const record = suggestions[i];
      if (!record) return;
      selected.push(record.id);
      search.value = "";
      commit();
      open();
    }

    search.addEventListener("input", (e) => {
      e.stopPropagation();
      open();
    });
    search.addEventListener("focus", open);
    search.addEventListener("blur", close);
    for (const type of ["focusin", "mousedown"]) {
      document.addEventListener(type, (e) => {
        if (!picker.contains(e.target)) close();
      });
    }
    search.addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        if (listbox.hidden) return open();
        const step = e.key === "ArrowDown" ? 1 : -1;
        if (suggestions.length) setActive((active + step + suggestions.length) % suggestions.length);
      } else if (e.key === "Enter") {
        e.preventDefault();
        if (!listbox.hidden && active >= 0) choose(active);
      } else if (e.key === "Escape") {
        close();
      } else if (e.key === "Backspace" && !search.value && selected.length) {
        selected.pop();
        commit();
        open();
      }
    });
    picker.querySelector(".picker-box").addEventListener("click", (e) => {
      if (!e.target.closest("button")) search.focus();
    });

    hidden.value = selected.join(",");
    renderSelected();
  }

  function setupListFilter(form) {
    const rows = [...document.querySelectorAll("[data-list] > tr[data-id]")];
    const count = form.querySelector("[data-count]");
    const empty = document.querySelector("[data-empty]");
    const list = document.querySelector("[data-list]");
    const table = list?.closest("table");
    // Lists marked `data-require-filter` stay empty until a search or facet is set.
    const requireFilter = form.dataset.requireFilter !== undefined;
    const collapsible = rows.some((row) => row.querySelector("[data-toggle]"));
    const expanded = new Set();
    // "Expand all" shows the whole hierarchy. Otherwise opening a modality focuses
    // that branch and hides the other modalities at the same level.
    let showAll = false;

    // Ancestors of a modality row, nearest first (facets.broader starts with the row itself).
    function ancestorsOf(record) {
      return (record.facets.broader || []).slice(1);
    }

    function parentOf(record) {
      return ancestorsOf(record)[0] || "";
    }

    function apply() {
      const values = readFilters(form);
      const tokens = tokenize(values.q || "");
      const constraints = facetConstraints(form, values);
      const filtering = tokens.length > 0 || constraints.length > 0;
      // A name search or an input/output modality lists models. Fields marked
      // `data-narrow`, such as model type, only narrow that list.
      const listing =
        !requireFilter ||
        tokens.length > 0 ||
        constraints.some(([key]) => {
          const name = key.replace(/_declared$/, "");
          return form.elements[name]?.dataset.narrow === undefined;
        });
      // Parents of expanded modalities. A modality at one of those levels stays
      // visible only when it is the expanded one, so its siblings drop out.
      const focusedLevel = new Set();
      if (collapsible && !filtering && !showAll) {
        for (const id of expanded) {
          const record = byId.get(id);
          if (record) focusedLevel.add(parentOf(record));
        }
      }
      let matched = 0;
      let shown = 0;
      for (const row of rows) {
        const record = byId.get(row.dataset.id);
        const matches =
          !!record &&
          matchesText(record, tokens) &&
          constraints.every(([key, accepted]) =>
            accepted.some((value) => (record.facets[key] || []).includes(value)),
          );
        const onPath = !!record && ancestorsOf(record).every((a) => expanded.has(a));
        const focused =
          !record ||
          showAll ||
          expanded.has(row.dataset.id) ||
          !focusedLevel.has(parentOf(record));
        const reachable = !collapsible || filtering || (onPath && focused);
        row.hidden = !(listing && matches && reachable);
        if (matches) matched += 1;
        if (!row.hidden) shown += 1;
      }
      if (list) list.classList.toggle("filtering", collapsible && filtering);
      if (table && requireFilter) table.hidden = shown === 0;
      if (count) {
        count.textContent = !listing || (collapsible && !filtering) ? "" : `${matched} of ${rows.length}`;
      }
      if (empty) empty.hidden = !listing || shown > 0;
      highlightModalities(rows, values);
      saveState(form);
    }

    function setExpanded(row, open) {
      const toggle = row.querySelector("[data-toggle]");
      if (!toggle) return;
      toggle.setAttribute("aria-expanded", String(open));
      const name = (toggle.getAttribute("aria-label") || "").replace(
        /^(?:Show narrower modalities of |Go back from )/,
        "",
      );
      if (name) {
        toggle.setAttribute(
          "aria-label",
          open ? `Go back from ${name}` : `Show narrower modalities of ${name}`,
        );
      }
      if (open) expanded.add(row.dataset.id);
      else expanded.delete(row.dataset.id);
    }

    if (collapsible) {
      list.addEventListener("click", (e) => {
        const toggle = e.target.closest("[data-toggle]");
        if (!toggle) return;
        const row = toggle.closest("tr");
        const open = !expanded.has(row.dataset.id);
        if (open && !showAll) {
          // Keep a single path, so a previously opened branch does not stay expanded.
          const record = byId.get(row.dataset.id);
          const keep = new Set(record ? [row.dataset.id, ...ancestorsOf(record)] : []);
          for (const other of rows) {
            if (!keep.has(other.dataset.id)) setExpanded(other, false);
          }
        }
        setExpanded(row, open);
        if (!open) {
          // Collapsing a modality also collapses everything below it.
          for (const other of rows) {
            const record = byId.get(other.dataset.id);
            if (record && ancestorsOf(record).includes(row.dataset.id)) setExpanded(other, false);
          }
        }
        apply();
        if (open) row.scrollIntoView({ block: "nearest" });
      });
      form.querySelector("[data-expand-all]")?.addEventListener("click", () => {
        showAll = true;
        rows.forEach((row) => setExpanded(row, true));
        apply();
      });
      form.querySelector("[data-collapse-all]")?.addEventListener("click", () => {
        showAll = false;
        rows.forEach((row) => setExpanded(row, false));
        apply();
      });
    }

    restoreState(form);
    form.querySelectorAll("[data-modality-picker]").forEach(setupModalityPicker);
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
      // Models are listed only for a text query. Other types can still be browsed by type alone.
      if (!tokens.length && (!values.type || values.type === "model")) {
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
