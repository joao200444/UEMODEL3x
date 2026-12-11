(function () {
  const h = UM.h;

  UM.table = function (options) {
    const columns = options.columns;
    const keyName = options.key || "id";
    let rows = [];
    let sortKey = options.sort || null;
    let sortDir = options.sortDir || 1;
    let selected = null;
    const body = h("tbody");
    const head = h(
      "tr",
      {},
      columns.map((column) =>
        h("th", {
          style: column.width ? { width: column.width } : null,
          onclick: () => {
            if (column.sortable === false) return;
            sortDir = sortKey === column.key ? -sortDir : 1;
            sortKey = column.key;
            render();
          },
        }, column.label)
      )
    );
    const wrap = h("div", { class: "tablewrap" }, h("table", { class: "t" }, h("thead", {}, head), body));

    function cell(column, row) {
      const value = column.render ? column.render(row) : row[column.key];
      const td = h("td", { class: column.mono ? "mono" : "" });
      if (value instanceof Node) td.append(value);
      else td.textContent = value == null ? "" : value;
      if (column.cls) td.className += ` ${column.cls(row)}`;
      if (column.title) td.title = String(column.title(row));
      return td;
    }

    function makeRow(row) {
      const tr = h("tr", { "data-key": row[keyName] }, columns.map((column) => cell(column, row)));
      if (row[keyName] === selected) tr.classList.add("sel");
      tr.addEventListener("click", () => select(row[keyName], true));
      if (options.onMenu) tr.addEventListener("contextmenu", (event) => { select(row[keyName], false); options.onMenu(row, event); });
      if (options.onDouble) tr.addEventListener("dblclick", () => options.onDouble(row));
      return tr;
    }

    function ordered() {
      if (!sortKey) return rows;
      const column = columns.find((item) => item.key === sortKey);
      const pick = column && column.sortValue ? column.sortValue : (row) => row[sortKey];
      return [...rows].sort((a, b) => {
        const x = pick(a);
        const y = pick(b);
        return (x > y ? 1 : x < y ? -1 : 0) * sortDir;
      });
    }

    function render() {
      const stick = wrap.scrollTop + wrap.clientHeight >= wrap.scrollHeight - 30;
      body.replaceChildren(...ordered().map(makeRow));
      if (options.follow && stick) wrap.scrollTop = wrap.scrollHeight;
    }

    function select(key, notify) {
      selected = key;
      for (const tr of body.children) tr.classList.toggle("sel", tr.dataset.key === String(key));
      if (notify && options.onSelect) options.onSelect(rows.find((row) => row[keyName] === key));
    }

    return {
      el: wrap,
      setRows(next) { rows = next; render(); },
      append(extra) {
        if (!extra.length) return;
        rows = rows.concat(extra);
        if (sortKey) { render(); return; }
        const stick = wrap.scrollTop + wrap.clientHeight >= wrap.scrollHeight - 30;
        body.append(
          ...extra.map((row) => {
            const tr = makeRow(row);
            if (options.flash !== false) tr.classList.add("flash");
            return tr;
          })
        );
        if (options.follow && stick) wrap.scrollTop = wrap.scrollHeight;
      },
      replace(key, row) {
        const index = rows.findIndex((item) => item[keyName] === key);
        if (index >= 0) { rows[index] = row; render(); }
      },
      clear() { rows = []; selected = null; body.replaceChildren(); },
      select,
      get rows() { return rows; },
      get selected() { return rows.find((row) => row[keyName] === selected) || null; },
      get size() { return rows.length; },
    };
  };

  UM.tabs = function (items, options) {
    options = options || {};
    const buttons = {};
    const panes = {};
    const bar = h("div", { class: "tabs" });
    const holder = h("div", { style: { display: "flex", flexDirection: "column", flex: 1, minHeight: 0, gap: "10px" } });
    function activate(id) {
      for (const key of Object.keys(buttons)) {
        buttons[key].classList.toggle("active", key === id);
        panes[key].classList.toggle("active", key === id);
      }
      if (options.onChange) options.onChange(id);
    }
    for (const item of items) {
      buttons[item.id] = h("button", { class: "tab", onclick: () => activate(item.id) }, item.label);
      panes[item.id] = h("div", { class: "tabpane" }, item.content);
      bar.append(buttons[item.id]);
      holder.append(panes[item.id]);
    }
    activate(options.initial || items[0].id);
    const wrapper = h("div", { style: { display: "flex", flexDirection: "column", flex: 1, minHeight: 0, gap: "10px" } }, bar, holder);
    return { el: wrapper, activate, bar };
  };

  function packageView(info) {
    const rows = [
      ["Versão UE4", info.ue4],
      ["Versão UE5", info.ue5 || "—"],
      ["Cabeçalho", `${UM.fmt.num(info.header)} bytes`],
      ["Pasta", info.folder || "—"],
      ["Nomes", UM.fmt.num(info.names)],
      ["Exports", UM.fmt.num(info.exports)],
      ["Imports", UM.fmt.num(info.imports)],
    ];
    const kv = h("div", { class: "kv" }, rows.map(([k, v]) => [h("span", {}, k), h("span", {}, String(v))]));
    const names = h("div", { class: "names" }, (info.name_list || []).map((name) => h("div", { title: name }, name)));
    return h("div", { class: "pad" }, kv, h("div", { class: "pane-title" }, "Tabela de nomes"), names);
  }

  function stageFor(data, path, hold) {
    if (data.kind === "image") {
      const viewer = UM.textureViewer({ src: data.src, source_width: data.width, source_height: data.height, format: data.format || "IMG", mips: 1, srgb: true });
      hold(viewer);
      return viewer.el;
    }
    if (data.kind === "audio") {
      return h("div", { class: "audiobox" }, UM.icon("play"), h("audio", { controls: true, src: data.src }));
    }
    if (data.kind === "text") {
      const note = data.clipped ? "\n\n... texto truncado pelo limite de pré-visualização" : "";
      return h("pre", { class: "code" }, data.text + note);
    }
    if (data.kind === "package" && data.asset) {
      const viewer = UM.assetView(path, data.asset);
      hold(viewer);
      return viewer.el;
    }
    if (data.kind === "package") return packageView(data.info);
    if (data.kind === "big") return UM.empty("inbox", "Arquivo grande demais para visualizar", "Exporte para abrir fora do programa");
    return h("pre", { class: "code hex" }, data.hex || "");
  }

  UM.previewPane = function () {
    let current = null;
    let mode = "view";
    const title = h("div", { class: "ttl" }, "Nenhum arquivo selecionado");
    const meta = h("div", { class: "meta" });
    const stage = h("div", { class: "stage" }, UM.empty("file", "Selecione um arquivo", "A pré-visualização aparece aqui"));
    const buttons = {};
    const mini = h("div", { class: "mini" }, [["view", "Visualizar"], ["hex", "Hex"]].map(([id, label]) => (buttons[id] = h("button", { class: id === mode ? "active" : "", onclick: () => setMode(id) }, label))));
    const wideButton = UM.btn("", { cls: "small icon", icon: "arrow", title: "Ampliar painel", onclick: () => {
      const host = el.closest(".explorer, .search-split");
      if (host) host.classList.toggle("wide");
    } });
    const windowButton = UM.btn("", { cls: "small icon", icon: "window", title: "Abrir em outra janela", onclick: () => current && UM.try("open_viewer", current.path) });
    let live = null;
    const exportButton = UM.btn("Exportar", { cls: "small", icon: "download", onclick: () => current && UM.exportPaths([current.path], []) });
    const copyButton = UM.btn("", { cls: "small icon", icon: "copy", title: "Copiar caminho", onclick: () => current && UM.copy(current.path) });
    const bar = h("div", { class: "filebar" }, title, mini, wideButton, windowButton, copyButton, exportButton);
    const el = h("div", { class: "preview" }, bar, meta, stage);
    const viewer = h("div", { class: "viewer" }, el);

    function release() {
      if (live && live.dispose) live.dispose();
      live = null;
    }

    function paint() {
      if (!current) return;
      const data = current.data;
      release();
      const rich = mode !== "hex" && (data.kind === "image" || (data.kind === "package" && data.asset));
      stage.classList.toggle("rich", rich);
      stage.replaceChildren(mode === "hex" ? h("pre", { class: "code hex" }, data.hex || "") : stageFor(data, current.path, (viewer) => { live = viewer; }));
      for (const [id, button] of Object.entries(buttons)) button.classList.toggle("active", id === mode);
    }

    function setMode(next) {
      mode = next;
      paint();
    }

    function chips(data, path, container) {
      const parts = [UM.extChip(data.ext), h("span", { class: "pill" }, UM.fmt.size(data.size))];
      if (container) parts.push(h("span", { class: "pill" }, container));
      if (data.width) parts.push(h("span", { class: "pill" }, `${data.width}×${data.height}`));
      if (data.note) parts.push(h("span", { class: "pill" }, data.note));
      return parts;
    }

    return {
      el: viewer,
      async show(path) {
        title.textContent = path.split("/").pop();
        title.title = path;
        release();
        stage.classList.remove("rich");
        stage.replaceChildren(UM.empty("refresh", "Lendo arquivo..."));
        const result = await UM.try("file_preview", path);
        if (!result) {
          stage.replaceChildren(UM.empty("x", "Não foi possível ler este arquivo"));
          return;
        }
        current = { path: result.path || path, data: result.preview };
        meta.replaceChildren(...chips(result.preview, path, result.container));
        mode = result.preview.kind === "image" || result.preview.kind === "audio" || result.preview.kind === "text" || result.preview.kind === "package" ? "view" : "hex";
        paint();
      },
      clear() {
        release();
        current = null;
        title.textContent = "Nenhum arquivo selecionado";
        meta.replaceChildren();
        stage.replaceChildren(UM.empty("file", "Selecione um arquivo", "A pré-visualização aparece aqui"));
      },
      get path() { return current ? current.path : null; },
    };
  };

  UM.exportPaths = async function (files, folders) {
    const started = await UM.try("export_paths", files, folders);
    if (!started) return;
    UM.toast(`Exportando ${UM.fmt.num(started.count)} arquivo(s)`, "ok");
    UM.pollJob(started.job, {
      onDone(job) {
        if (job.state === "erro") { UM.toast(job.message, "bad"); return; }
        const result = job.result || {};
        UM.toast(`Exportados ${UM.fmt.num(result.exported || 0)}${result.failed ? `, ${result.failed} falharam` : ""}`, result.failed ? "bad" : "ok");
      },
    });
  };

  UM.fileMenu = function (event, row) {
    UM.menu(event, [
      { label: "Exportar arquivo", run: () => UM.exportPaths([row.path], []) },
      { label: "Copiar caminho", run: () => UM.copy(row.path) },
      { label: "Mostrar no explorador", run: () => UM.views.explorer.reveal(row.path) },
    ]);
  };

  UM.fileColumns = function (withPath) {
    return [
      { key: "name", label: "Nome", render: (row) => h("span", {}, UM.extChip(row.ext), withPath ? row.path : row.name), title: (row) => row.path },
      { key: "size", label: "Tamanho", width: "110px", mono: true, render: (row) => UM.fmt.size(row.size), sortValue: (row) => row.size },
      { key: "container", label: "Pacote", width: "190px", cls: () => "dim" },
    ];
  };
})();
