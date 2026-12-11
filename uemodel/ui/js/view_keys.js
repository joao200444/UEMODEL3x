(function () {
  const h = UM.h;
  let table, label, guid, key;

  function paint(keys) {
    table.setRows(keys.map((item, index) => ({ ...item, index, id: String(index) })));
  }

  async function load() {
    const result = await UM.try("keys_get");
    if (result) paint(result.keys);
  }

  async function add() {
    const result = await UM.try("keys_add", label.value, guid.value, key.value);
    if (!result) return;
    paint(result.keys);
    label.value = "";
    guid.value = "";
    key.value = "";
    UM.toast("Chave salva. Monte os pacotes novamente", "ok");
    UM.refresh();
  }

  UM.register("keys", {
    label: "Chaves AES",
    title: "Chaves AES",
    subtitle: "Chaves de 256 bits para abrir pacotes criptografados",
    fill: true,
    build(root) {
      label = h("input", { type: "text", placeholder: "Nome do jogo" });
      guid = h("input", { type: "text", placeholder: "Opcional" });
      key = h("input", { type: "text", placeholder: "0x... com 64 caracteres hexadecimais ou base64", spellcheck: "false" });
      table = UM.table({
        key: "id",
        flash: false,
        columns: [
          { key: "label", label: "Nome" },
          { key: "guid", label: "GUID", width: "290px", mono: true, render: (row) => (/^0+$/.test(row.guid) ? "qualquer pacote" : row.guid) },
          { key: "key", label: "Chave", mono: true, render: (row) => `${row.key.slice(0, 10)}…${row.key.slice(-6)}`, title: (row) => row.key },
          { key: "x", label: "", width: "70px", sortable: false, render: (row) => UM.btn("", { cls: "small icon danger", icon: "trash", onclick: async () => { const r = await UM.try("keys_remove", row.index); if (r) { paint(r.keys); UM.refresh(); } } }) },
        ],
      });
      root.append(
        h("div", { class: "card" }, h("h3", {}, UM.icon("keys"), "Adicionar chave"), h("div", { class: "formcard" }, h("label", {}, "Nome", label), h("label", {}, "GUID do pacote", guid), h("label", {}, "Chave AES", key), UM.btn("Salvar", { cls: "primary", icon: "plus", onclick: add }))),
        h("div", { class: "hint" }, "Cada pacote criptografado testa as chaves cadastradas até encontrar a correta. Deixe o GUID vazio para usar a chave em qualquer pacote."),
        table.el
      );
      load();
    },
    show: load,
  });
})();
