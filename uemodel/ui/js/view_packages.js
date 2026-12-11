(function () {
  const h = UM.h;
  let table, progress, info;

  function statePill(row) {
    if (row.error) return h("span", { class: "state-pill bad", title: row.error }, row.encrypted ? "chave" : "erro");
    return h("span", { class: `state-pill ${row.mounted ? "ok" : "wait"}` }, row.mounted ? "montado" : "pendente");
  }

  async function refresh() {
    const result = await UM.try("containers_list");
    if (!result) return;
    table.setRows(result.containers);
    info.textContent = `${result.containers.length} pacote(s)`;
    UM.refresh();
  }

  UM.mountPaths = async function (paths) {
    const started = await UM.try("containers_mount", paths);
    if (!started) return;
    UM.pollJob(started.job, {
      onStatus: (job) => progress.update(job),
      async onDone(job) {
        progress.hide();
        if (job.state === "erro") { UM.toast(job.message, "bad"); return; }
        const result = job.result || {};
        UM.toast(`${result.mounted} montado(s), ${UM.fmt.num(result.files || 0)} arquivos${result.failed ? `, ${result.failed} com problema` : ""}`, result.failed ? "bad" : "ok");
        await refresh();
        UM.views.explorer.reload();
      },
    });
  };

  UM.pickEngine = function () {
    const body = h("p", { class: "hint" }, "Escolha o motor do jogo. Unreal lê pacotes .pak e IoStore. Unity lê bundles .unity3d, .assets e cenas.");
    return UM.dialog("Qual motor o jogo usa?", body, [
      { label: "Unreal Engine", value: "unreal" },
      { label: "Unity", value: "unity" },
      { label: "Detectar automaticamente", value: "auto", primary: true },
      { label: "Cancelar", value: null },
    ]);
  };

  UM.openGame = async function () {
    const engine = await UM.pickEngine();
    if (!engine) return;
    const picked = await UM.try("pick_folder", "Pasta do jogo");
    if (!picked || !picked.path) return;
    const result = await UM.try("game_scan", picked.path, engine);
    if (!result) return;
    UM.show("packages");
    table.setRows(result.containers);
    info.textContent = `${result.containers.length} pacote(s)`;
    UM.refresh();
  };

  UM.register("packages", {
    label: "Pacotes",
    title: "Pacotes",
    fill: true,
    build(root) {
      info = h("span", { class: "hint" }, "");
      progress = UM.progress();
      table = UM.table({
        key: "path",
        sort: "rel",
        flash: false,
        columns: [
          { key: "rel", label: "Pacote", render: (row) => row.rel, title: (row) => row.path },
          { key: "kind", label: "Tipo", width: "80px", mono: true },
          { key: "version", label: "Versão", width: "90px", mono: true },
          { key: "encrypted", label: "Cripto", width: "100px", render: (row) => UM.lockPill(row.encrypted), sortValue: (row) => row.encrypted },
          { key: "size", label: "Tamanho", width: "110px", mono: true, render: (row) => UM.fmt.size(row.size) },
          { key: "files", label: "Arquivos", width: "100px", mono: true, render: (row) => (row.mounted ? UM.fmt.num(row.files) : "—") },
          { key: "state", label: "Estado", width: "110px", render: statePill, sortable: false },
        ],
        onMenu: (row, event) => UM.menu(event, [{ label: "Montar este pacote", run: () => UM.mountPaths([row.path]) }, { label: "Copiar caminho", run: () => UM.copy(row.path) }]),
        onDouble: (row) => UM.mountPaths([row.path]),
      });
      root.append(
        h(
          "div",
          { class: "toolbar" },
          UM.btn("Abrir pasta do jogo", { cls: "primary", icon: "folder", onclick: () => UM.openGame() }),
          UM.btn("Montar selecionado", { icon: "play", onclick: () => table.selected ? UM.mountPaths([table.selected.path]) : UM.toast("Selecione um pacote", "bad") }),
          UM.btn("Montar tudo", { icon: "packages", onclick: () => UM.mountPaths([]) }),
          UM.btn("Desmontar", { cls: "danger", icon: "x", onclick: async () => { await UM.try("containers_unmount"); await refresh(); UM.views.explorer.reload(); } }),
          h("span", { class: "grow" }),
          info
        ),
        progress.el,
        table.el
      );
      refresh();
    },
    show: refresh,
  });
})();
