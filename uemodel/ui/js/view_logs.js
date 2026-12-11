(function () {
  const h = UM.h;
  let table;

  UM.register("logs", {
    label: "Registros",
    title: "Registros",
    fill: true,
    build(root) {
      table = UM.table({
        key: "n",
        follow: true,
        columns: [
          { key: "time", label: "Hora", width: "90px", mono: true },
          { key: "kind", label: "Tipo", width: "90px", cls: (row) => (row.kind === "error" ? "s5" : "dim") },
          { key: "message", label: "Mensagem" },
        ],
      });
      root.append(h("div", { class: "toolbar" }, UM.btn("Limpar", { icon: "trash", onclick: async () => { await UM.try("events_clear"); table.clear(); } })), table.el);
    },
    push(items) {
      table.append(items);
    },
  });
})();
