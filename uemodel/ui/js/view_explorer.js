(function () {
  const h = UM.h;
  const nodes = new Map();
  let table, preview, crumbs, filter, treeBox, notice;
  let currentFolder = "";
  let loadedFiles = [];

  function makeNode(dir, depth) {
    const chev = UM.icon("chevron", `chev ${dir.expandable ? "" : "none"}`);
    const line = h("div", { class: "line", style: { paddingLeft: `${8 + depth * 14}px` } }, chev, UM.icon("folder"), h("span", { class: "nm" }, dir.name));
    const children = h("div", { class: "children" });
    const node = h("div", { class: "node" }, line, children);
    const state = { node, line, children, dir, loaded: false, depth };
    nodes.set(dir.path, state);
    line.addEventListener("click", (event) => {
      if (event.target.closest(".chev")) {
        toggle(state, false);
        return;
      }
      const collapse = state.node.classList.contains("open") && currentFolder === dir.path;
      toggle(state, !collapse);
      open(dir.path);
    });
    line.addEventListener("contextmenu", (event) => UM.menu(event, [
      { label: "Exportar pasta", run: () => UM.exportPaths([], [dir.path]) },
      { label: "Copiar caminho", run: () => UM.copy(dir.path) },
    ]));
    return state;
  }

  async function loadChildren(state) {
    if (state.loaded) return;
    const result = await UM.try("tree_list", state.dir.path);
    if (!result) return;
    state.loaded = true;
    state.children.replaceChildren(...result.dirs.map((dir) => makeNode(dir, state.depth + 1).node));
  }

  async function toggle(state, forceOpen) {
    await loadChildren(state);
    const open = forceOpen ? true : !state.node.classList.contains("open");
    state.node.classList.toggle("open", open);
  }

  function markSelected(path) {
    for (const [key, state] of nodes) state.line.classList.toggle("sel", key === path);
  }

  function paintCrumbs(path) {
    const parts = path ? path.split("/") : [];
    crumbs.replaceChildren(h("span", {}, "/"), ...parts.flatMap((part, index) => [h("span", {}, index === parts.length - 1 ? "" : ""), index === parts.length - 1 ? h("b", {}, part) : h("span", {}, `${part}/`)]));
  }

  async function open(path) {
    currentFolder = path;
    markSelected(path);
    paintCrumbs(path);
    const result = await UM.try("tree_list", path);
    if (!result) return;
    loadedFiles = result.files;
    notice.textContent = result.truncated ? `Mostrando ${UM.fmt.num(result.files.length)} de ${UM.fmt.num(result.total)} arquivos` : `${UM.fmt.num(result.files.length)} arquivo(s)`;
    applyFilter();
  }

  function applyFilter() {
    const query = filter.value.trim().toLowerCase();
    table.setRows(query ? loadedFiles.filter((row) => row.name.toLowerCase().includes(query)) : loadedFiles);
  }

  async function loadRoot() {
    nodes.clear();
    const result = await UM.try("tree_list", "");
    treeBox.replaceChildren();
    if (!result || (!result.dirs.length && !result.files.length)) {
      treeBox.append(UM.empty("packages", "Nenhum pacote montado", "Abra a pasta do jogo e monte os pacotes"));
      table.clear();
      notice.textContent = "";
      return;
    }
    treeBox.append(...result.dirs.map((dir) => makeNode(dir, 0).node));
    if (result.files.length) {
      loadedFiles = result.files;
      table.setRows(loadedFiles);
    }
  }

  async function reveal(path) {
    UM.show("explorer");
    const parts = path.split("/");
    parts.pop();
    let acc = "";
    for (const part of parts) {
      acc = acc ? `${acc}/${part}` : part;
      const state = nodes.get(acc);
      if (!state) break;
      await toggle(state, true);
    }
    await open(parts.join("/"));
    table.select(path, true);
    const row = table.el.querySelector(".sel");
    if (row) row.scrollIntoView({ block: "center" });
  }

  UM.register("explorer", {
    label: "Explorador",
    title: "Explorador",
    fill: true,
    async build(root) {
      table = UM.table({
        key: "path",
        columns: UM.fileColumns(false),
        sort: "name",
        flash: false,
        onSelect: (row) => row && preview.show(row.path),
        onMenu: (row, event) => UM.fileMenu(event, row),
      });
      preview = UM.previewPane();
      crumbs = h("div", { class: "crumbs" });
      notice = h("span", { class: "hint" }, "");
      filter = h("input", { type: "search", placeholder: "Filtrar nesta pasta", style: { width: "200px" } });
      filter.addEventListener("input", applyFilter);
      treeBox = h("div", { class: "tree" });
      const left = h("div", { class: "col-card" }, h("div", { class: "pane-title" }, UM.icon("folder"), "Pastas"), treeBox);
      const middle = h(
        "div",
        { class: "col-card" },
        h("div", { class: "toolbar" }, crumbs, h("span", { class: "grow" }), notice, filter, UM.btn("Exportar pasta", { cls: "small", icon: "download", onclick: () => UM.exportPaths([], [currentFolder]) })),
        table.el
      );
      const right = h("div", { class: "col-card" }, preview.el);
      root.append(h("div", { class: "explorer" }, left, middle, right));
      await loadRoot();
    },
    show() {
      if (!nodes.size) loadRoot();
    },
    reload: loadRoot,
    reveal,
  });
})();
