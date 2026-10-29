(function () {
  "use strict";

  const SVG_NS = "http://www.w3.org/2000/svg";
  const ROOT = document.body.dataset.root || "";
  const GAP_X = 56;
  const GAP_Y = 14;
  const FOREST_GAP = 40;
  const PAD = 96;
  const MAX_SUGGESTIONS = 8;

  const data = JSON.parse(document.getElementById("modality-graph").textContent);
  const nodes = data.nodes;
  const edges = data.edges;
  const byId = new Map(nodes.map((n) => [n.id, n]));

  const parent = new Map();
  const children = new Map(nodes.map((n) => [n.id, []]));
  for (const edge of edges) {
    if (edge.kind !== "broader") continue;
    parent.set(edge.source, edge.target);
    children.get(edge.target).push(edge.source);
  }
  const roots = nodes.filter((n) => !parent.has(n.id)).map((n) => n.id);
  // Each root tree is packed onto shelves so the overview stays wide rather than a single tall column.
  const SHELF = 1400;

  const viewport = document.querySelector("[data-graph-viewport]");
  const stage = document.querySelector("[data-graph-stage]");
  const svg = document.querySelector("[data-graph-edges]");
  const nodeLayer = document.querySelector("[data-graph-nodes]");
  const panel = document.querySelector("[data-graph-panel]");
  const findInput = document.querySelector("[data-graph-find]");
  const findList = document.querySelector("[data-graph-suggestions]");

  const buttons = new Map();
  for (const node of nodes) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "graph-node";
    button.dataset.id = node.id;
    button.textContent = node.name;
    button.title = node.id;
    button.addEventListener("click", () => select(node.id));
    nodeLayer.appendChild(button);
    buttons.set(node.id, button);
  }

  function layout() {
    for (const node of nodes) {
      const button = buttons.get(node.id);
      node.width = button.offsetWidth;
      node.height = button.offsetHeight;
    }

    const slot = new Map();
    function subtreeHeight(id) {
      if (slot.has(id)) return slot.get(id);
      const kids = children.get(id);
      let block = 0;
      kids.forEach((kid, i) => {
        block += subtreeHeight(kid);
        if (i) block += GAP_Y;
      });
      const height = Math.max(byId.get(id).height, block);
      slot.set(id, height);
      return height;
    }

    function layoutTree(rootId) {
      const depth = new Map();
      const members = [];
      (function walk(id, level) {
        depth.set(id, level);
        members.push(id);
        for (const kid of children.get(id)) walk(kid, level + 1);
      })(rootId, 0);
      const maxDepth = Math.max(...members.map((id) => depth.get(id)));
      const colWidth = Array.from({ length: maxDepth + 1 }, () => 0);
      for (const id of members) {
        const level = depth.get(id);
        colWidth[level] = Math.max(colWidth[level], byId.get(id).width);
      }
      const colX = [0];
      for (let level = 1; level <= maxDepth; level++) {
        colX[level] = colX[level - 1] + colWidth[level - 1] + GAP_X;
      }

      function place(id, top) {
        const node = byId.get(id);
        const kids = children.get(id);
        const span = subtreeHeight(id);
        node.x = colX[depth.get(id)];
        node.y = top + (span - node.height) / 2;
        if (!kids.length) return;
        let block = 0;
        kids.forEach((kid, i) => {
          block += subtreeHeight(kid);
          if (i) block += GAP_Y;
        });
        let y = top + (span - block) / 2;
        for (const kid of kids) {
          place(kid, y);
          y += subtreeHeight(kid) + GAP_Y;
        }
      }
      place(rootId, 0);

      let minX = Infinity;
      let minY = Infinity;
      let maxX = -Infinity;
      let maxY = -Infinity;
      for (const id of members) {
        const node = byId.get(id);
        minX = Math.min(minX, node.x);
        minY = Math.min(minY, node.y);
        maxX = Math.max(maxX, node.x + node.width);
        maxY = Math.max(maxY, node.y + node.height);
      }
      return { members, minX, minY, width: maxX - minX, height: maxY - minY };
    }

    let x = PAD;
    let y = PAD;
    let rowHeight = 0;
    for (const box of roots.map(layoutTree)) {
      if (x > PAD && x + box.width > PAD + SHELF) {
        x = PAD;
        y += rowHeight + FOREST_GAP;
        rowHeight = 0;
      }
      const dx = x - box.minX;
      const dy = y - box.minY;
      for (const id of box.members) {
        const node = byId.get(id);
        node.x += dx;
        node.y += dy;
      }
      x += box.width + FOREST_GAP;
      rowHeight = Math.max(rowHeight, box.height);
    }

    for (const node of nodes) {
      const button = buttons.get(node.id);
      button.style.left = `${node.x}px`;
      button.style.top = `${node.y}px`;
    }
  }

  function borderPoint(node, towardX, towardY) {
    const cx = node.x + node.width / 2;
    const cy = node.y + node.height / 2;
    const dx = towardX - cx;
    const dy = towardY - cy;
    if (!dx && !dy) return { x: cx, y: cy };
    const scale = Math.min(
      dx ? node.width / 2 / Math.abs(dx) : Infinity,
      dy ? node.height / 2 / Math.abs(dy) : Infinity,
    );
    return { x: cx + dx * scale, y: cy + dy * scale };
  }

  function edgePath(edge) {
    const source = byId.get(edge.source);
    const target = byId.get(edge.target);
    if (edge.kind === "broader") {
      const x1 = target.x + target.width;
      const y1 = target.y + target.height / 2;
      const x2 = source.x;
      const y2 = source.y + source.height / 2;
      const mid = (x1 + x2) / 2;
      return `M ${x1} ${y1} C ${mid} ${y1}, ${mid} ${y2}, ${x2} ${y2}`;
    }
    const from = borderPoint(source, target.x + target.width / 2, target.y + target.height / 2);
    const to = borderPoint(target, source.x + source.width / 2, source.y + source.height / 2);
    const dx = to.x - from.x;
    const dy = to.y - from.y;
    const dist = Math.hypot(dx, dy) || 1;
    const bend = Math.min(72, dist * 0.28);
    const ox = (-dy / dist) * bend;
    const oy = (dx / dist) * bend;
    return `M ${from.x} ${from.y} C ${from.x + dx * 0.35 + ox} ${from.y + dy * 0.35 + oy}, ${from.x + dx * 0.65 + ox} ${from.y + dy * 0.65 + oy}, ${to.x} ${to.y}`;
  }

  function drawEdges() {
    const defs = document.createElementNS(SVG_NS, "defs");
    const marker = document.createElementNS(SVG_NS, "marker");
    marker.setAttribute("id", "arrow-alternate");
    marker.setAttribute("markerUnits", "userSpaceOnUse");
    marker.setAttribute("viewBox", "0 0 10 10");
    marker.setAttribute("refX", "9");
    marker.setAttribute("refY", "5");
    marker.setAttribute("markerWidth", "7");
    marker.setAttribute("markerHeight", "7");
    marker.setAttribute("orient", "auto");
    const head = document.createElementNS(SVG_NS, "path");
    head.setAttribute("d", "M 0 0 L 10 5 L 0 10 z");
    marker.appendChild(head);
    defs.appendChild(marker);

    let maxX = 0;
    let maxY = 0;
    for (const node of nodes) {
      maxX = Math.max(maxX, node.x + node.width);
      maxY = Math.max(maxY, node.y + node.height);
    }
    svg.setAttribute("width", String(maxX + PAD));
    svg.setAttribute("height", String(maxY + PAD));
    svg.replaceChildren(defs);
    for (const edge of edges) {
      const path = document.createElementNS(SVG_NS, "path");
      path.setAttribute("d", edgePath(edge));
      path.dataset.source = edge.source;
      path.dataset.target = edge.target;
      if (edge.kind === "broader") {
        path.setAttribute("class", "edge-broader");
      } else {
        path.setAttribute("class", "edge-alternate");
        path.setAttribute("marker-end", "url(#arrow-alternate)");
      }
      svg.appendChild(path);
    }
  }

  let scale = 1;
  let tx = 0;
  let ty = 0;
  let selected = "";

  let moved = false;

  function applyTransform() {
    stage.style.transform = `translate(${tx}px, ${ty}px) scale(${scale})`;
    // Keep strokes about the same size on screen when the overview is scaled down.
    const px = (n) => String(n / scale);
    svg.style.setProperty("--edge-width", px(1.75));
    svg.style.setProperty("--edge-width-strong", px(2.5));
    svg.style.setProperty("--edge-dash", `${px(6)} ${px(4)}`);
    const marker = svg.querySelector("#arrow-alternate");
    if (marker) {
      marker.setAttribute("markerWidth", px(8));
      marker.setAttribute("markerHeight", px(8));
    }
  }

  function graphBounds() {
    let minX = Infinity;
    let minY = Infinity;
    let maxX = -Infinity;
    let maxY = -Infinity;
    for (const node of nodes) {
      minX = Math.min(minX, node.x);
      minY = Math.min(minY, node.y);
      maxX = Math.max(maxX, node.x + node.width);
      maxY = Math.max(maxY, node.y + node.height);
    }
    return { minX, minY, width: maxX - minX, height: maxY - minY };
  }

  function fit() {
    const bounds = graphBounds();
    const pad = 28;
    const availableW = Math.max(viewport.clientWidth - pad * 2, 1);
    const availableH = Math.max(viewport.clientHeight - pad * 2, 1);
    scale = Math.min(availableW / bounds.width, availableH / bounds.height, 1.4);
    tx = (viewport.clientWidth - bounds.width * scale) / 2 - bounds.minX * scale;
    ty = (viewport.clientHeight - bounds.height * scale) / 2 - bounds.minY * scale;
    applyTransform();
  }

  function centerOn(node) {
    const cx = node.x + node.width / 2;
    const cy = node.y + node.height / 2;
    tx = viewport.clientWidth / 2 - cx * scale;
    ty = viewport.clientHeight / 2 - cy * scale;
    applyTransform();
  }

  function updateHighlight() {
    const raised = [];
    for (const path of svg.querySelectorAll("path")) {
      const on =
        !!selected && (path.dataset.source === selected || path.dataset.target === selected);
      path.classList.toggle("incident", on);
      if (on) raised.push(path);
    }
    for (const path of raised) svg.appendChild(path);
    for (const [id, button] of buttons) {
      const on = id === selected;
      button.classList.toggle("selected", on);
      button.setAttribute("aria-pressed", String(on));
    }
  }

  function fillPanel(node) {
    panel.hidden = false;
    panel.querySelector("[data-panel-title]").textContent = node.name;
    panel.querySelector("[data-panel-description]").textContent = node.description;
    panel.querySelector("[data-panel-id]").textContent = node.id;
    const list = panel.querySelector("[data-panel-descriptors]");
    const empty = panel.querySelector("[data-panel-empty]");
    list.replaceChildren();
    empty.hidden = node.descriptors.length > 0;
    list.hidden = node.descriptors.length === 0;
    for (const descriptor of node.descriptors) {
      const item = document.createElement("li");
      const link = document.createElement("a");
      link.href = ROOT + descriptor.url;
      link.textContent = descriptor.name;
      item.appendChild(link);
      const meta = document.createElement("span");
      meta.className = "muted";
      const bits = [descriptor.datatype];
      if (descriptor.multivalued) bits.push("multivalued");
      if (descriptor.unit) bits.push(descriptor.unit);
      meta.textContent = bits.filter(Boolean).join(" · ");
      item.appendChild(meta);
      if (descriptor.value) {
        const value = document.createElement("code");
        value.textContent = descriptor.value;
        item.appendChild(value);
        if (descriptor.fixed_by) {
          const note = document.createElement("span");
          note.className = "inherited";
          note.textContent = `fixed by ${descriptor.fixed_by}`;
          item.appendChild(note);
        }
      }
      if (descriptor.source) {
        const note = document.createElement("span");
        note.className = "inherited";
        note.textContent = `inherited from ${descriptor.source}`;
        item.appendChild(note);
      }
      list.appendChild(item);
    }
    const page = panel.querySelector("[data-modality-page]");
    page.href = ROOT + node.url;
  }

  function select(id) {
    const node = byId.get(id);
    if (!node) return;
    selected = id;
    moved = true;
    updateHighlight();
    fillPanel(node);
    requestAnimationFrame(() => centerOn(node));
    buttons.get(id).focus({ preventScroll: true });
  }

  function closePanel() {
    const previous = selected;
    selected = "";
    panel.hidden = true;
    updateHighlight();
    if (previous) buttons.get(previous)?.focus({ preventScroll: true });
  }

  panel.querySelector("[data-panel-close]").addEventListener("click", closePanel);
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && selected && !findList.hidden) return;
    if (event.key === "Escape" && selected) closePanel();
  });

  viewport.addEventListener(
    "wheel",
    (event) => {
      event.preventDefault();
      moved = true;
      const rect = viewport.getBoundingClientRect();
      const px = event.clientX - rect.left;
      const py = event.clientY - rect.top;
      const factor = event.deltaY < 0 ? 1.12 : 1 / 1.12;
      const next = Math.min(2.5, Math.max(0.2, scale * factor));
      const ratio = next / scale;
      tx = px - (px - tx) * ratio;
      ty = py - (py - ty) * ratio;
      scale = next;
      applyTransform();
    },
    { passive: false },
  );

  let dragging = false;
  let lastX = 0;
  let lastY = 0;
  viewport.addEventListener("pointerdown", (event) => {
    if (event.button !== 0 || event.target.closest(".graph-node")) return;
    moved = true;
    dragging = true;
    lastX = event.clientX;
    lastY = event.clientY;
    viewport.setPointerCapture(event.pointerId);
    viewport.classList.add("dragging");
  });
  viewport.addEventListener("pointermove", (event) => {
    if (!dragging) return;
    tx += event.clientX - lastX;
    ty += event.clientY - lastY;
    lastX = event.clientX;
    lastY = event.clientY;
    applyTransform();
  });
  function endDrag() {
    dragging = false;
    viewport.classList.remove("dragging");
  }
  viewport.addEventListener("pointerup", endDrag);
  viewport.addEventListener("pointercancel", endDrag);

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

  function tokenize(query) {
    return query.toLowerCase().split(/\s+/).filter(Boolean);
  }

  function scoreNode(node, tokens) {
    const name = node.name.toLowerCase();
    let score = 0;
    for (const token of tokens) {
      if (name === token) score += 10;
      else if (name.startsWith(token)) score += 5;
      else if (name.includes(token)) score += 3;
      else if (node.id.toLowerCase().includes(token)) score += 2;
      else score += 1;
    }
    return score;
  }

  let suggestions = [];
  let active = -1;

  function closeFind() {
    findList.hidden = true;
    findInput.setAttribute("aria-expanded", "false");
    findInput.removeAttribute("aria-activedescendant");
    active = -1;
  }

  function setActive(index) {
    active = index;
    [...findList.children].forEach((item, i) => item.setAttribute("aria-selected", String(i === index)));
    const item = findList.children[index];
    if (item && item.id) {
      findInput.setAttribute("aria-activedescendant", item.id);
      item.scrollIntoView({ block: "nearest" });
    } else {
      findInput.removeAttribute("aria-activedescendant");
    }
  }

  function openFind() {
    const tokens = tokenize(findInput.value);
    const matches = tokens.length
      ? nodes
          .filter((node) => {
            const text = `${node.name} ${node.id}`.toLowerCase();
            return tokens.every((token) => text.includes(token));
          })
          .map((node) => [scoreNode(node, tokens), node])
          .sort((a, b) => b[0] - a[0] || a[1].name.localeCompare(b[1].name))
          .map(([, node]) => node)
      : [];
    suggestions = matches.slice(0, MAX_SUGGESTIONS);
    findList.replaceChildren();
    if (!tokens.length) {
      closeFind();
      return;
    }
    suggestions.forEach((node, i) => {
      const item = document.createElement("li");
      item.id = `graph-suggestions-${i}`;
      item.setAttribute("role", "option");
      item.innerHTML = highlight(node.name, tokens);
      item.addEventListener("mousedown", (event) => {
        event.preventDefault();
        choose(i);
      });
      findList.appendChild(item);
    });
    if (!suggestions.length) {
      const item = document.createElement("li");
      item.className = "empty";
      item.textContent = "No matching modalities.";
      findList.appendChild(item);
    } else if (matches.length > suggestions.length) {
      const item = document.createElement("li");
      item.className = "muted more";
      item.textContent = `${matches.length - suggestions.length} more, refine the search…`;
      findList.appendChild(item);
    }
    findList.hidden = false;
    findInput.setAttribute("aria-expanded", "true");
    setActive(suggestions.length ? 0 : -1);
  }

  function choose(index) {
    const node = suggestions[index];
    if (!node) return;
    findInput.value = node.name;
    closeFind();
    select(node.id);
  }

  findInput.addEventListener("input", openFind);
  findInput.addEventListener("focus", openFind);
  findInput.addEventListener("blur", closeFind);
  findInput.addEventListener("keydown", (event) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (findList.hidden) return openFind();
      if (!suggestions.length) return;
      const step = event.key === "ArrowDown" ? 1 : -1;
      setActive((active + step + suggestions.length) % suggestions.length);
    } else if (event.key === "Enter") {
      event.preventDefault();
      if (!findList.hidden && active >= 0) choose(active);
    } else if (event.key === "Escape" && !findList.hidden) {
      event.stopPropagation();
      closeFind();
    }
  });

  document.querySelector("[data-graph-fit]").addEventListener("click", fit);

  layout();
  drawEdges();
  new ResizeObserver(() => {
    if (!moved && viewport.clientWidth >= 80 && viewport.clientHeight >= 80) fit();
  }).observe(viewport);
  requestAnimationFrame(fit);
})();
