(function () {
  const h = UM.h;
  const GROUPS = [
    ["Visão geral", ["dashboard"]],
    ["Explorar", ["explorer", "search"]],
    ["Jogo", ["packages", "keys"]],
    ["Sistema", ["logs", "settings"]],
  ];
  const SUBTITLES = {
    dashboard: "Resumo do jogo aberto e primeiros passos",
    explorer: "Navegue pelas pastas dos pacotes montados e visualize cada arquivo",
    search: "Procure arquivos por nome ou caminho em todos os pacotes",
    packages: "Pacotes .pak e IoStore encontrados na pasta do jogo",
    keys: "Chaves de 256 bits para abrir pacotes criptografados",
    logs: "Eventos internos da leitura e da exportação",
    settings: "Pastas, Oodle e limites de pré-visualização",
  };
  const MARK = `<svg class="mark" viewBox="0 0 48 48" aria-hidden="true"><defs><linearGradient id="mk" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#c4b5fd"/><stop offset="1" stop-color="#6d28d9"/></linearGradient></defs><rect width="48" height="48" rx="13" fill="url(#mk)"/><path d="M24 10 36 17v14L24 38 12 31V17z" fill="none" stroke="#fff" stroke-width="3" stroke-linejoin="round"/><path d="M12 17l12 7 12-7M24 24v14" fill="none" stroke="#fff" stroke-width="3" stroke-linejoin="round"/></svg>`;
  const navButtons = {};
  const containers = {};
  let current = null;

  UM.show = function (id) {
    const view = UM.views[id];
    if (!view) return;
    if (current && UM.views[current].hide) UM.views[current].hide();
    current = id;
    for (const key of Object.keys(containers)) {
      containers[key].classList.toggle("active", key === id);
      navButtons[key].classList.toggle("active", key === id);
    }
    document.getElementById("view-title").textContent = view.title || view.label;
    document.getElementById("view-sub").textContent = view.subtitle || SUBTITLES[id] || "";
    if (view.show) view.show();
  };

  UM.refresh = async function () {
    let state;
    try {
      state = await UM.call("state");
    } catch (error) {
      return;
    }
    UM.state = state;
    const stats = state.stats;
    const on = stats.mounted > 0;
    document.getElementById("nav-status").classList.toggle("on", on);
    document.getElementById("nav-status-title").textContent = on ? `${stats.mounted} pacote(s) montado(s)` : "Nenhum pacote montado";
    document.getElementById("nav-status-addr").textContent = `${UM.fmt.num(stats.files)} arquivos`;
    document.getElementById("nav-status-meta").textContent = stats.root || "Abra a pasta do jogo";
    for (const view of Object.values(UM.views)) {
      if (view.tick) view.tick(state);
    }
  };

  async function pullEvents() {
    let result;
    try {
      result = await UM.call("events_since", UM.cursor.events);
    } catch (error) {
      return;
    }
    UM.cursor.events = result.last;
    if (result.items.length) UM.views.logs.push(result.items);
    for (const item of result.items) {
      if (item.kind === "error") UM.toast(item.message, "bad");
    }
  }

  function actions() {
    const list = [];
    for (const id of GROUPS.flatMap((group) => group[1])) {
      const view = UM.views[id];
      list.push({ icon: id, label: `Ir para ${view.label}`, hint: SUBTITLES[id] || "Painel", run: () => UM.show(id) });
    }
    list.push(
      { icon: "folder", label: "Abrir pasta do jogo", hint: "Ação", run: () => UM.openGame() },
      { icon: "packages", label: "Montar todos os pacotes", hint: "Ação", run: () => UM.mountPaths([]) },
      { icon: "download", label: "Abrir pasta de exportação", hint: "Ação", run: () => UM.try("open_folder", "exports") },
      { icon: "trash", label: "Desmontar pacotes", hint: "Ação", run: () => UM.try("containers_unmount").then(() => { UM.refresh(); UM.views.explorer.reload(); }) }
    );
    return list;
  }

  function openPalette() {
    const palette = document.getElementById("palette");
    const input = h("input", { type: "text", placeholder: "Digite para ir a uma tela ou executar uma ação", spellcheck: "false" });
    const list = h("div", { class: "palette-list" });
    const all = actions();
    let shown = all;
    let index = 0;
    const close = () => { palette.hidden = true; palette.replaceChildren(); };
    const draw = () => {
      list.replaceChildren(
        ...(shown.length
          ? shown.map((item, position) => {
              const row = h("div", { class: `palette-item ${position === index ? "sel" : ""}` }, UM.icon(item.icon), h("span", {}, item.label), h("small", {}, item.hint));
              row.addEventListener("click", () => { close(); item.run(); });
              row.addEventListener("mousemove", () => { if (index !== position) { index = position; draw(); } });
              return row;
            })
          : [h("div", { class: "empty" }, "Nada encontrado")])
      );
      const selected = list.querySelector(".sel");
      if (selected) selected.scrollIntoView({ block: "nearest" });
    };
    input.addEventListener("input", () => {
      const query = input.value.trim().toLowerCase();
      shown = all.filter((item) => item.label.toLowerCase().includes(query) || item.hint.toLowerCase().includes(query));
      index = 0;
      draw();
    });
    input.addEventListener("keydown", (event) => {
      if (event.key === "ArrowDown") { index = Math.min(shown.length - 1, index + 1); draw(); event.preventDefault(); }
      else if (event.key === "ArrowUp") { index = Math.max(0, index - 1); draw(); event.preventDefault(); }
      else if (event.key === "Enter" && shown[index]) { const item = shown[index]; close(); item.run(); }
      else if (event.key === "Escape") close();
    });
    palette.addEventListener("mousedown", (event) => { if (event.target === palette) close(); });
    palette.replaceChildren(h("div", { class: "palette-box" }, h("div", { class: "field" }, UM.icon("search"), input, h("kbd", {}, "Esc")), list));
    palette.hidden = false;
    draw();
    input.focus();
  }

  async function bootViewer(path) {
    document.body.classList.add("viewer-window");
    await UM.ready;
    const pane = UM.previewPane();
    document.getElementById("app").replaceChildren(pane.el);
    await pane.show(path);
  }

  async function boot() {
    const target = new URLSearchParams(location.search).get("viewer");
    if (target) {
      await bootViewer(target);
      return;
    }
    document.getElementById("brand").innerHTML = `${MARK}<div><b>UEModel3x</b><small>EXPLORADOR DE ARQUIVOS UNREAL</small></div>`;
    document.getElementById("cmdk-icon").replaceChildren(UM.icon("search"));
    document.getElementById("cmdk").addEventListener("click", openPalette);
    document.addEventListener("keydown", (event) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") { event.preventDefault(); openPalette(); }
    });
    const nav = document.getElementById("nav-items");
    const views = document.getElementById("views");
    for (const [label, ids] of GROUPS) {
      nav.append(h("div", { class: "nav-label" }, label));
      for (const id of ids) {
        const view = UM.views[id];
        if (!view) continue;
        navButtons[id] = h("button", { class: "nav-item", onclick: () => UM.show(id) }, UM.icon(id), h("span", {}, view.label));
        nav.append(navButtons[id]);
        containers[id] = h("div", { class: `view ${view.fill ? "fill" : ""}`, id: `v-${id}` });
        views.append(containers[id]);
      }
    }
    await UM.ready;
    for (const id of Object.keys(containers)) {
      const view = UM.views[id];
      if (view && view.build) await view.build(containers[id]);
    }
    const openButton = document.getElementById("top-open");
    openButton.replaceChildren(UM.icon("folder"), "Abrir pasta do jogo");
    openButton.addEventListener("click", () => UM.openGame());
    const mountButton = document.getElementById("top-mount");
    mountButton.replaceChildren(UM.icon("packages"), "Montar tudo");
    mountButton.addEventListener("click", () => UM.mountPaths([]));
    await UM.refresh();
    UM.show("dashboard");
    setInterval(UM.refresh, 2500);
    setInterval(pullEvents, 1500);
  }

  boot();
})();
