(function () {
  const h = UM.h;
  let hero, stats, steps, ranking, locked;

  function stat(label, value, sub, grad) {
    return h("div", { class: "card stat" }, h("div", { class: "label" }, label), h("b", { class: grad ? "grad" : "" }, value), h("span", { class: "sub" }, sub));
  }

  function step(done, text, hint) {
    return h("div", { class: `check ${done ? "done" : ""}` }, h("span", { class: "tick" }, UM.icon("check")), h("div", {}, h("div", {}, text), h("div", { class: "hint" }, hint)));
  }

  function paint() {
    const s = UM.state.stats || {};
    stats.replaceChildren(
      stat("Pacotes", UM.fmt.num(s.containers || 0), `${UM.fmt.num(s.encrypted || 0)} criptografados`),
      stat("Montados", UM.fmt.num(s.mounted || 0), s.locked ? `${s.locked} com problema` : "prontos para navegar", true),
      stat("Arquivos", UM.fmt.num(s.files || 0), "no sistema de arquivos virtual"),
      stat("Tamanho", UM.fmt.size(s.bytes || 0), "descomprimido")
    );
    steps.replaceChildren(
      step(!!s.root, "Abrir a pasta do jogo", s.root || "Use o botão no topo da tela"),
      step((UM.state.keys || 0) > 0 || !(s.encrypted > 0), "Informar a chave AES", s.encrypted ? `${s.encrypted} pacote(s) criptografado(s)` : "Nenhum pacote exige chave"),
      step((s.mounted || 0) > 0, "Montar os pacotes", `${UM.fmt.num(s.mounted || 0)} montado(s)`),
      step((s.files || 0) > 0, "Explorar e exportar", "Abra o Explorador na barra lateral")
    );
    const top = s.top || [];
    const max = top.length ? top[0].count : 1;
    ranking.replaceChildren(
      ...(top.length
        ? top.map((item) => h("div", { class: "rank" }, h("span", { class: "name" }, item.ext), h("span", { class: "val" }, UM.fmt.num(item.count)), h("div", { class: "bar" }, h("i", { style: { width: `${Math.max(3, (item.count / max) * 100)}%` } }))))
        : [UM.empty("inbox", "Nada montado ainda", "Os tipos de arquivo aparecem aqui")])
    );
    locked.textContent = s.oodle ? `Oodle: ${s.oodle}` : "Oodle não encontrado — pacotes comprimidos com Oodle não abrirão";
  }

  UM.register("dashboard", {
    label: "Painel",
    title: "Painel",
    async build(root) {
      stats = h("div", { class: "grid g4" });
      steps = h("div", {});
      ranking = h("div", {});
      locked = h("div", { class: "hint", style: { marginTop: "10px" } });
      hero = h(
        "div",
        { class: "card glow hero" },
        h(
          "div",
          {},
          h("h2", {}, "Explore os arquivos do seu jogo Unreal"),
          h("p", {}, "Abra a pasta do jogo e escolha Unreal ou Unity. No Unreal, informe a chave AES quando existir e navegue pelos pacotes .pak e IoStore. No Unity, navegue por bundles, cenas e assets. Em ambos há pré-visualização 3D, texturas e exportação.")
        ),
        h("div", { class: "toolbar" }, UM.btn("Abrir pasta do jogo", { cls: "primary", icon: "folder", onclick: () => UM.openGame() }), UM.btn("Explorador", { icon: "explorer", onclick: () => UM.show("explorer") }))
      );
      root.append(
        hero,
        stats,
        h("div", { class: "grid g2" }, h("div", { class: "card" }, h("h3", {}, UM.icon("check"), "Primeiros passos"), steps), h("div", { class: "card" }, h("h3", {}, UM.icon("explorer"), "Tipos de arquivo"), ranking, locked))
      );
      paint();
    },
    show: paint,
    tick: paint,
  });
})();
