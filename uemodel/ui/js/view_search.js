(function () {
  const h = UM.h;
  const QUICK = ["uasset", "umap", "uexp", "ubulk", "json", "ini", "png", "wem", "locres", "uplugin"];
  let table, preview, input, count;
  const active = new Set();
  let timer = 0;

  async function run() {
    const query = input.value.trim();
    if (!query && !active.size) {
      table.clear();
      count.textContent = "";
      return;
    }
    const result = await UM.try("file_search", query, [...active], 3000);
    if (!result) return;
    table.setRows(result.results);
    count.textContent = `${UM.fmt.num(result.results.length)} resultado(s)${result.results.length >= 3000 ? " (limite)" : ""}`;
  }

  function chip(ext) {
    const node = h("span", { class: "chip toggle", onclick: () => {
      if (active.has(ext)) active.delete(ext); else active.add(ext);
      node.classList.toggle("on", active.has(ext));
      run();
    } }, ext);
    return node;
  }

  UM.register("search", {
    label: "Pesquisa",
    title: "Pesquisa",
    fill: true,
    build(root) {
      input = h("input", { type: "search", placeholder: "Nome ou parte do caminho. Separe termos com espaço", style: { flex: 1 } });
      input.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(run, 220); });
      count = h("span", { class: "hint" }, "");
      table = UM.table({
        key: "path",
        columns: UM.fileColumns(true),
        flash: false,
        onSelect: (row) => row && preview.show(row.path),
        onMenu: (row, event) => UM.fileMenu(event, row),
        onDouble: (row) => UM.views.explorer.reveal(row.path),
      });
      preview = UM.previewPane();
      root.append(
        h("div", { class: "toolbar" }, UM.icon("search"), input, count),
        h("div", { class: "toolbar" }, QUICK.map(chip)),
        h("div", { class: "search-split" }, h("div", { class: "col-card" }, table.el), h("div", { class: "col-card" }, preview.el))
      );
    },
    show() { input.focus(); },
  });
})();
