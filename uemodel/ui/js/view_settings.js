(function () {
  const h = UM.h;
  const fields = {};

  function pathRow(name, placeholder, pick) {
    fields[name] = h("input", { type: "text", placeholder, spellcheck: "false" });
    const row = h("div", { class: "input-row" }, fields[name]);
    if (pick) row.append(UM.btn("Escolher", { icon: "folder", onclick: async () => { const r = await UM.try("pick_folder", "Escolher pasta"); if (r && r.path) fields[name].value = r.path; } }));
    return row;
  }

  async function load() {
    const result = await UM.try("settings_get");
    if (!result) return;
    const s = result.settings;
    fields.game_dir.value = s.game_dir;
    fields.export_dir.value = s.export_dir;
    fields.oodle_path.value = s.oodle_path;
    fields.preview_limit_mb.value = s.preview_limit_mb;
    fields.text_limit_kb.value = s.text_limit_kb;
  }

  async function save() {
    const values = {
      game_dir: fields.game_dir.value.trim(),
      export_dir: fields.export_dir.value.trim(),
      oodle_path: fields.oodle_path.value.trim(),
      preview_limit_mb: Number(fields.preview_limit_mb.value) || 64,
      text_limit_kb: Number(fields.text_limit_kb.value) || 512,
    };
    const result = await UM.try("settings_set", values);
    if (result) { UM.toast("Configurações salvas", "ok"); UM.refresh(); }
  }

  UM.register("settings", {
    label: "Configurações",
    title: "Configurações",
    build(root) {
      fields.preview_limit_mb = h("input", { type: "number", min: 1 });
      fields.text_limit_kb = h("input", { type: "number", min: 16 });
      const form = h(
        "div",
        { class: "form" },
        h("label", { class: "k" }, "Pasta do jogo"), pathRow("game_dir", "Pasta do jogo (Unreal ou Unity)", true),
        h("label", { class: "k" }, "Pasta de exportação"), h("div", { class: "input-row" }, pathRow("export_dir", "Destino dos arquivos exportados", true), UM.btn("Abrir", { icon: "folder", onclick: () => UM.try("open_folder", "exports") })),
        h("label", { class: "k" }, "Biblioteca Oodle (oo2core.dll)"), pathRow("oodle_path", "Opcional. Detectada na pasta do jogo", false),
        h("label", { class: "k" }, "Limite de pré-visualização (MB)"), fields.preview_limit_mb,
        h("label", { class: "k" }, "Limite de texto (KB)"), fields.text_limit_kb
      );
      root.append(h("div", { class: "card" }, h("h3", {}, UM.icon("settings"), "Geral"), form, h("div", { class: "toolbar", style: { marginTop: "18px" } }, UM.btn("Salvar", { cls: "primary", icon: "check", onclick: save }))));
      load();
    },
    show: load,
  });
})();
