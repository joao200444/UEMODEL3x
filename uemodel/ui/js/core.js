(function () {
  const UM = (window.UM = {
    views: {},
    order: [],
    state: { stats: {}, keys: 0 },
    cursor: { events: 0 },
  });

  UM.h = function (tag, props, ...kids) {
    const el = document.createElement(tag);
    for (const [key, value] of Object.entries(props || {})) {
      if (value === false || value == null) continue;
      if (key === "class") el.className = value;
      else if (key === "style" && typeof value === "object") Object.assign(el.style, value);
      else if (key === "html") el.innerHTML = value;
      else if (key === "value" || key === "checked" || key === "disabled" || key === "selected") el[key] = value;
      else if (key.startsWith("on") && typeof value === "function") el.addEventListener(key.slice(2).toLowerCase(), value);
      else el.setAttribute(key, value === true ? "" : value);
    }
    for (const kid of kids.flat(Infinity)) {
      if (kid == null || kid === false) continue;
      el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
    }
    return el;
  };

  UM.ready = new Promise((resolve) => {
    if (window.pywebview && window.pywebview.api) resolve();
    else window.addEventListener("pywebviewready", () => resolve());
  });

  UM.call = async function (name, ...args) {
    await UM.ready;
    const result = await window.pywebview.api[name](...args);
    if (!result || result.ok === false) throw new Error((result && result.error) || "falha desconhecida");
    return result;
  };

  UM.try = async function (name, ...args) {
    try {
      return await UM.call(name, ...args);
    } catch (error) {
      UM.toast(error.message, "bad");
      return null;
    }
  };

  UM.esc = function (text) {
    return String(text).replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[char]));
  };

  const TOAST_MS = 3200;
  const TOAST_MAX = 4;
  const toastLive = new Map();

  UM.toast = function (message, kind) {
    const box = document.getElementById("toasts");
    const existing = toastLive.get(message);
    if (existing && existing.node.isConnected) {
      existing.count += 1;
      existing.node.textContent = `${message} (x${existing.count})`;
      clearTimeout(existing.timer);
      existing.timer = setTimeout(existing.close, TOAST_MS);
      return;
    }
    const node = UM.h("div", { class: `toast ${kind || ""}` }, message);
    const entry = { node, count: 1, timer: 0 };
    entry.close = () => {
      clearTimeout(entry.timer);
      node.remove();
      if (toastLive.get(message) === entry) toastLive.delete(message);
    };
    toastLive.set(message, entry);
    box.append(node);
    while (box.children.length > TOAST_MAX) box.firstElementChild.remove();
    node.addEventListener("click", entry.close);
    entry.timer = setTimeout(entry.close, TOAST_MS);
  };

  UM.copy = async function (text) {
    try {
      await navigator.clipboard.writeText(text);
    } catch (error) {
      const area = UM.h("textarea", { style: { position: "fixed", opacity: 0 } });
      area.value = text;
      document.body.append(area);
      area.select();
      document.execCommand("copy");
      area.remove();
    }
    UM.toast("Copiado", "ok");
  };

  UM.dialog = function (title, body, buttons) {
    return new Promise((resolve) => {
      const overlay = document.getElementById("overlay");
      const close = (value) => {
        overlay.hidden = true;
        overlay.replaceChildren();
        resolve(value);
      };
      const row = UM.h(
        "div",
        { class: "row" },
        buttons.map((button) => UM.h("button", { class: `btn ${button.primary ? "primary" : ""}`, onclick: () => close(button.value) }, button.label))
      );
      overlay.replaceChildren(UM.h("div", { class: "dialog" }, UM.h("h3", {}, title), body, row));
      overlay.hidden = false;
    });
  };

  UM.menu = function (event, items) {
    event.preventDefault();
    const menu = document.getElementById("menu");
    menu.replaceChildren(
      ...items.map((item) => (item === "-" ? UM.h("hr") : UM.h("button", { onclick: () => { menu.hidden = true; item.run(); } }, item.label)))
    );
    menu.hidden = false;
    menu.style.left = `${Math.min(event.clientX, window.innerWidth - menu.offsetWidth - 8)}px`;
    menu.style.top = `${Math.min(event.clientY, window.innerHeight - menu.offsetHeight - 8)}px`;
  };

  document.addEventListener("click", () => {
    document.getElementById("menu").hidden = true;
  });

  UM.register = function (id, config) {
    UM.views[id] = { id, ...config };
    UM.order.push(id);
  };

  UM.go = function (id) {
    UM.show(id);
  };

  const ICONS = {
    dashboard: '<rect x="3" y="3" width="7" height="9" rx="2"/><rect x="14" y="3" width="7" height="5" rx="2"/><rect x="14" y="12" width="7" height="9" rx="2"/><rect x="3" y="16" width="7" height="5" rx="2"/>',
    explorer: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
    packages: '<path d="m12 3 8 4.5v9L12 21l-8-4.5v-9z"/><path d="m4 7.5 8 4.5 8-4.5M12 12v9"/>',
    keys: '<circle cx="8" cy="15" r="4"/><path d="m11 12 9-9M16 7l3 3M14 9l2 2"/>',
    logs: '<path d="M4 6h16M4 12h16M4 18h10"/>',
    settings: '<path d="M4 7h10M18 7h2M4 17h2M10 17h10"/><circle cx="16" cy="7" r="2"/><circle cx="8" cy="17" r="2"/>',
    play: '<path d="m6 4 14 8-14 8z"/>',
    stop: '<rect x="6" y="6" width="12" height="12" rx="2"/>',
    trash: '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>',
    copy: '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V6a2 2 0 0 1 2-2h8"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    x: '<path d="m6 6 12 12M18 6 6 18"/>',
    lock: '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
    unlock: '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 7-2.6"/>',
    check: '<path d="m5 12 5 5 9-10"/>',
    download: '<path d="M12 4v11M7 11l5 5 5-5M5 20h14"/>',
    folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    file: '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4"/>',
    chevron: '<path d="m9 6 6 6-6 6"/>',
    arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
    window: '<path d="M14 4h6v6M20 4l-8 8M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
    inbox: '<path d="M3 13l3-8h12l3 8v6H3z"/><path d="M3 13h5l1 3h6l1-3h5"/>',
    refresh: '<path d="M20 11a8 8 0 0 0-14.3-4.6L4 8"/><path d="M4 4v4h4"/><path d="M4 13a8 8 0 0 0 14.3 4.6L20 16"/><path d="M20 20v-4h-4"/>',
  };

  UM.icon = function (name, extra) {
    const holder = document.createElement("span");
    holder.innerHTML = `<svg class="i ${extra || ""}" viewBox="0 0 24 24" aria-hidden="true">${ICONS[name] || ""}</svg>`;
    return holder.firstChild;
  };

  UM.btn = function (label, options) {
    options = options || {};
    return UM.h("button", { class: `btn ${options.cls || ""}`, onclick: options.onclick, title: options.title, disabled: options.disabled }, options.icon ? UM.icon(options.icon) : null, label);
  };

  UM.empty = function (icon, title, text) {
    return UM.h("div", { class: "empty" }, UM.icon(icon), UM.h("b", {}, title), text ? UM.h("span", {}, text) : null);
  };

  UM.fmt = {
    size(bytes) {
      if (bytes == null) return "";
      if (bytes < 1024) return `${bytes} B`;
      if (bytes < 1048576) return `${(bytes / 1024).toFixed(1)} KB`;
      if (bytes < 1073741824) return `${(bytes / 1048576).toFixed(2)} MB`;
      return `${(bytes / 1073741824).toFixed(2)} GB`;
    },
    num(value) {
      return Number(value).toLocaleString("pt-BR");
    },
  };

  UM.pollJob = function (id, handlers) {
    let alive = true;
    const step = async () => {
      if (!alive) return;
      const result = await UM.try("job_status", id);
      if (!result) { alive = false; return; }
      const job = result.job;
      if (handlers.onStatus) handlers.onStatus(job);
      if (job.state === "executando") setTimeout(step, 350);
      else {
        alive = false;
        if (handlers.onDone) handlers.onDone(job);
      }
    };
    step();
    return () => { alive = false; };
  };

  UM.progress = function () {
    const label = UM.h("span", {}, "");
    const count = UM.h("span", {}, "");
    const fill = UM.h("i", { style: { width: "0%" } });
    const bar = UM.h("div", { class: "bar live" }, fill);
    const el = UM.h("div", { class: "progress", hidden: true }, UM.h("div", { class: "row" }, label, count), bar);
    return {
      el,
      update(job) {
        el.hidden = false;
        label.textContent = job.message || job.title;
        count.textContent = job.total ? `${job.done}/${job.total}` : "";
        fill.style.width = job.total ? `${Math.round((job.done / job.total) * 100)}%` : "6%";
        bar.classList.toggle("live", job.state === "executando");
      },
      hide() { el.hidden = true; },
    };
  };

  UM.lockPill = function (locked) {
    return UM.h("span", { class: `lockpill ${locked ? "locked" : "open"}` }, UM.icon(locked ? "lock" : "unlock"), locked ? "AES" : "livre");
  };

  UM.extChip = function (ext) {
    return UM.h("span", { class: `ext-chip ext-${ext}` }, ext || "—");
  };
})();
