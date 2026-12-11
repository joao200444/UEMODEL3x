(function () {
  const h = UM.h;
  const MAX_AUTO_OPEN_DEPTH = 1;
  const MAX_CHILDREN_SHOWN = 400;
  const ZOOM_STEP = 1.15;
  const MIN_ZOOM = 0.02;
  const MAX_ZOOM = 64;

  UM.textureViewer = function (tex) {
    const channels = { r: true, g: true, b: true, a: false };
    const view = { zoom: 1, x: 0, y: 0, dirty: true };
    const image = new Image();
    const canvas = h("canvas", { class: "tex-canvas" });
    const ctx = canvas.getContext("2d");
    const work = document.createElement("canvas");
    let pixels = null;
    let checker = null;

    image.onload = () => {
      work.width = image.naturalWidth;
      work.height = image.naturalHeight;
      const wctx = work.getContext("2d", { willReadFrequently: true });
      wctx.drawImage(image, 0, 0);
      pixels = wctx.getImageData(0, 0, work.width, work.height);
      fit();
    };
    image.src = tex.src;

    function composite() {
      const out = new ImageData(pixels.width, pixels.height);
      const src = pixels.data;
      const dst = out.data;
      const rgb = channels.r || channels.g || channels.b;
      const solo = [channels.r, channels.g, channels.b].filter(Boolean).length === 1;
      const alphaOnly = channels.a && !rgb;
      for (let i = 0; i < src.length; i += 4) {
        if (alphaOnly) { dst[i] = dst[i + 1] = dst[i + 2] = src[i + 3]; dst[i + 3] = 255; continue; }
        let r = channels.r ? src[i] : 0;
        let g = channels.g ? src[i + 1] : 0;
        let b = channels.b ? src[i + 2] : 0;
        if (solo) {
          const v = channels.r ? src[i] : channels.g ? src[i + 1] : src[i + 2];
          r = g = b = v;
        }
        dst[i] = r; dst[i + 1] = g; dst[i + 2] = b;
        dst[i + 3] = channels.a ? src[i + 3] : 255;
      }
      work.getContext("2d").putImageData(out, 0, 0);
    }

    function checkerPattern() {
      if (checker) return checker;
      const tile = document.createElement("canvas");
      tile.width = tile.height = 16;
      const t = tile.getContext("2d");
      t.fillStyle = "#14141f"; t.fillRect(0, 0, 16, 16);
      t.fillStyle = "#1d1d2b"; t.fillRect(0, 0, 8, 8); t.fillRect(8, 8, 8, 8);
      checker = ctx.createPattern(tile, "repeat");
      return checker;
    }

    function draw() {
      if (!pixels) return;
      const width = canvas.clientWidth;
      const height = canvas.clientHeight;
      if (!width || !height) return;
      const ratio = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = Math.round(width * ratio);
      canvas.height = Math.round(height * ratio);
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
      ctx.fillStyle = checkerPattern();
      ctx.fillRect(0, 0, width, height);
      composite();
      ctx.imageSmoothingEnabled = view.zoom < 1;
      ctx.drawImage(work, view.x, view.y, work.width * view.zoom, work.height * view.zoom);
      zoomLabel.textContent = `${Math.round(view.zoom * 100)}%`;
    }

    function fit() {
      if (!pixels) return;
      const width = canvas.clientWidth || 300;
      const height = canvas.clientHeight || 300;
      view.zoom = Math.min(width / work.width, height / work.height, 1) * 0.96;
      view.x = (width - work.width * view.zoom) / 2;
      view.y = (height - work.height * view.zoom) / 2;
      draw();
    }

    function actual() {
      if (!pixels) return;
      const width = canvas.clientWidth;
      const height = canvas.clientHeight;
      view.zoom = 1;
      view.x = (width - work.width) / 2;
      view.y = (height - work.height) / 2;
      draw();
    }

    function zoomAt(factor, px, py) {
      const next = Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, view.zoom * factor));
      const ratio = next / view.zoom;
      view.x = px - (px - view.x) * ratio;
      view.y = py - (py - view.y) * ratio;
      view.zoom = next;
      draw();
    }

    let drag = null;
    canvas.addEventListener("pointerdown", (event) => { canvas.setPointerCapture(event.pointerId); drag = { x: event.clientX, y: event.clientY }; });
    canvas.addEventListener("pointermove", (event) => {
      if (!drag) return;
      view.x += event.clientX - drag.x;
      view.y += event.clientY - drag.y;
      drag = { x: event.clientX, y: event.clientY };
      draw();
    });
    canvas.addEventListener("pointerup", () => { drag = null; });
    canvas.addEventListener("wheel", (event) => {
      event.preventDefault();
      const rect = canvas.getBoundingClientRect();
      zoomAt(event.deltaY < 0 ? ZOOM_STEP : 1 / ZOOM_STEP, event.clientX - rect.left, event.clientY - rect.top);
    }, { passive: false });
    canvas.addEventListener("dblclick", fit);

    const zoomLabel = h("span", { class: "hint" }, "");
    const buttons = {};
    const bar = h("div", { class: "tex-bar" },
      ["r", "g", "b", "a"].map((key) => (buttons[key] = h("span", { class: `chip toggle ch-${key} ${channels[key] ? "on" : ""}`, onclick: () => {
        channels[key] = !channels[key];
        if (!channels.r && !channels.g && !channels.b && !channels.a) channels[key] = true;
        for (const [id, node] of Object.entries(buttons)) node.classList.toggle("on", channels[id]);
        draw();
      } }, key.toUpperCase()))),
      h("button", { class: "v3d-mini", onclick: fit }, "Ajustar"),
      h("button", { class: "v3d-mini", onclick: actual }, "100%"),
      zoomLabel
    );
    const info = h("div", { class: "tex-info" },
      h("span", {}, `${tex.source_width}×${tex.source_height}`),
      h("span", {}, tex.format.replace("PF_", "")),
      h("span", {}, `${tex.mips} mips`),
      h("span", {}, tex.srgb ? "sRGB" : "linear")
    );
    const el = h("div", { class: "tex" }, bar, h("div", { class: "tex-stage" }, canvas), info);
    const observer = new ResizeObserver(() => draw());
    observer.observe(canvas);
    return { el, dispose() { observer.disconnect(); } };
  };

  function scalarNode(value) {
    if (value === null) return h("span", { class: "pv-null" }, "null");
    if (typeof value === "string") return h("span", { class: "pv-str" }, JSON.stringify(value));
    if (typeof value === "number") return h("span", { class: "pv-num" }, String(value));
    if (typeof value === "boolean") return h("span", { class: "pv-bool" }, String(value));
    return h("span", {}, String(value));
  }

  function isRef(value) {
    return value && typeof value === "object" && !Array.isArray(value) && "$ref" in value && "index" in value;
  }

  function summaryOf(value) {
    if (Array.isArray(value)) return `[${value.length}]`;
    return `{${Object.keys(value).length}}`;
  }

  function buildNode(key, value, depth, filter) {
    const keyNode = key === null ? null : h("span", { class: "pv-key" }, key);
    if (value === null || typeof value !== "object") {
      return h("div", { class: "pv-row" }, keyNode, keyNode ? h("span", { class: "pv-sep" }, ": ") : null, scalarNode(value));
    }
    if (isRef(value)) {
      return h("div", { class: "pv-row" }, keyNode, keyNode ? h("span", { class: "pv-sep" }, ": ") : null, h("span", { class: "pv-ref", title: value.$ref }, value.$ref || `#${value.index}`));
    }
    const entries = Array.isArray(value) ? value.map((item, index) => [String(index), item]) : Object.entries(value);
    const flat = entries.length <= 6 && entries.every(([, item]) => item === null || typeof item !== "object") && Array.isArray(value);
    if (flat) {
      return h("div", { class: "pv-row" }, keyNode, keyNode ? h("span", { class: "pv-sep" }, ": ") : null, h("span", { class: "pv-sum" }, "["), entries.map(([, item], index) => [index ? ", " : "", scalarNode(item)]), h("span", { class: "pv-sum" }, "]"));
    }
    const children = h("div", { class: "pv-children" });
    const head = h("div", { class: "pv-row pv-fold" }, h("span", { class: "pv-tw" }, "▸"), keyNode, keyNode ? h("span", { class: "pv-sep" }, ": ") : null, h("span", { class: "pv-sum" }, summaryOf(value)));
    const node = h("div", { class: "pv-node" }, head, children);
    let built = false;
    function open(state) {
      node.classList.toggle("open", state);
      head.firstChild.textContent = state ? "▾" : "▸";
      if (state && !built) {
        built = true;
        const shown = entries.slice(0, MAX_CHILDREN_SHOWN);
        children.append(...shown.map(([k, item]) => buildNode(k, item, depth + 1, filter)));
        if (entries.length > shown.length) children.append(h("div", { class: "pv-row pv-more" }, `... mais ${entries.length - shown.length} itens`));
      }
    }
    head.addEventListener("click", () => open(!node.classList.contains("open")));
    if (depth < MAX_AUTO_OPEN_DEPTH || filter) open(true);
    return node;
  }

  UM.propertiesViewer = function (path, index) {
    const body = h("div", { class: "pv-body" }, UM.empty("refresh", "Lendo propriedades..."));
    const head = h("div", { class: "pv-head" });
    let raw = null;
    const search = h("input", { type: "search", placeholder: "Filtrar propriedade", style: { flex: 1 } });
    const copy = UM.btn("Copiar JSON", { cls: "small", icon: "copy", onclick: () => raw && UM.copy(JSON.stringify(raw.properties, null, 2)) });
    const bar = h("div", { class: "tex-bar" }, search, copy);

    function paint() {
      if (!raw) return;
      const query = search.value.trim().toLowerCase();
      let values = raw.properties;
      if (query) values = Object.fromEntries(Object.entries(values).filter(([key, item]) => key.toLowerCase().includes(query) || JSON.stringify(item).toLowerCase().includes(query)));
      body.replaceChildren(Object.keys(values).length ? buildNode(null, values, 0, !!query) : UM.empty("search", "Nada encontrado"));
    }
    search.addEventListener("input", paint);

    UM.try("asset_properties", path, index).then((result) => {
      if (!result) { body.replaceChildren(UM.empty("x", "Não foi possível ler as propriedades")); return; }
      raw = result.data;
      head.replaceChildren(
        h("span", { class: "pill" }, raw.class),
        h("span", { class: "pill" }, raw.name),
        raw.super ? h("span", { class: "pill" }, `herda ${raw.super}`) : null,
        h("span", { class: "pill" }, UM.fmt.size(raw.size))
      );
      paint();
    });
    return { el: h("div", { class: "pv" }, bar, head, body), dispose() {} };
  };

  const EXPORT_FORMATS = {
    mesh: [["fbx", "FBX (textura embutida)"], ["glb", "GLB (glTF)"], ["obj", "OBJ"], ["json", "JSON"]],
    texture: [["png", "PNG"], ["json", "JSON"]],
    text: [["txt", "Texto"], ["json", "JSON"]],
    audio: [["wav", "WAV"], ["json", "JSON"]],
    none: [["json", "JSON"]],
  };
  const DEFAULT_VIEWABLE = ["StaticMesh", "SkeletalMesh", "Texture2D", "Skeleton"];

  UM.assetView = function (rootPath, asset) {
    let path = rootPath;
    let current = asset.primary;
    let live = null;
    const refs = asset.refs || [];
    const viewHolder = h("div", { class: "asset-view" });
    const objects = h("div", { class: "asset-objects" });
    const refsBox = h("div", { class: "asset-objects" });
    const propsHolder = h("div", { class: "asset-props" });
    const exportBar = h("div", { class: "tex-bar" });
    const originLabel = h("div", { class: "asset-origin" });

    function dispose() {
      if (live && live.dispose) live.dispose();
      live = null;
    }

    function exportButtons(type) {
      exportBar.replaceChildren(
        h("span", { class: "hint" }, "Exportar:"),
        ...(EXPORT_FORMATS[type] || EXPORT_FORMATS.none).map(([fmt, label]) =>
          UM.btn(label, { cls: "small", icon: "download", onclick: async () => {
            const result = await UM.try("asset_export", path, fmt, Math.max(current, 0));
            if (result) UM.toast(`Salvo: ${result.file}`, "ok");
          } })
        )
      );
    }

    function mount(view, fromPath) {
      dispose();
      originLabel.textContent = fromPath && fromPath !== rootPath ? `Mostrando: ${fromPath}` : "";
      if (!view) {
        viewHolder.replaceChildren(UM.empty("inbox", asset.error || "Sem visualização direta", refs.length ? "Veja a aba Referências" : "Este asset não tem malha, textura nem esqueleto"));
        exportButtons("none");
        return;
      }
      if (view.type === "mesh") live = UM.viewer3d(view.mesh, { name: (fromPath || path).split("/").pop() });
      else if (view.type === "text") live = { el: h("pre", { class: "code" }, view.text.text + (view.text.clipped ? " ... texto truncado" : "")), dispose() {} };
      else if (view.type === "audio") live = { el: h("div", { class: "tex" }, h("audio", { controls: true, src: view.audio.src, style: { width: "100%" } })), dispose() {} };
      else live = UM.textureViewer(view.texture);
      viewHolder.replaceChildren(live.el);
      exportButtons(view.type);
    }

    async function openRef(target) {
      viewHolder.replaceChildren(UM.empty("refresh", "Carregando..."));
      const result = await UM.try("file_preview", target.path);
      const nested = result && result.preview.asset;
      path = target.path;
      current = nested ? nested.primary : 0;
      mount(nested ? nested.view : null, target.path);
      tabs.activate("view");
    }

    async function pick(index, row) {
      current = index;
      for (const node of objects.children) node.classList.toggle("sel", node === row);
      propsHolder.replaceChildren(UM.propertiesViewer(path, index).el);
      const cls = asset.exports[index].class;
      if ((asset.viewable || DEFAULT_VIEWABLE).includes(cls)) {
        viewHolder.replaceChildren(UM.empty("refresh", "Carregando..."));
        const result = await UM.try("asset_view", path, index);
        mount(result);
      }
    }

    objects.append(...asset.exports.map((item) => {
      const row = h("div", { class: `asset-obj ${item.index === current ? "sel" : ""}` }, h("b", {}, item.name), h("em", {}, item.class), h("span", {}, UM.fmt.size(item.size)));
      row.addEventListener("click", () => pick(item.index, row));
      return row;
    }));

    refsBox.append(...(refs.length ? refs.map((item) => {
      const row = h("div", { class: "asset-obj", title: item.path }, h("b", {}, item.name), h("em", {}, item.class), h("span", {}, "abrir"));
      row.addEventListener("click", () => {
        for (const node of refsBox.children) node.classList.toggle("sel", node === row);
        openRef(item);
      });
      return row;
    }) : [UM.empty("inbox", "Sem referências", "Nenhuma malha, textura ou esqueleto referenciado")]));

    mount(asset.view);
    propsHolder.append(UM.propertiesViewer(path, Math.max(current, 0)).el);

    const mainLabels = { texture: "Textura", text: "Texto", audio: "Áudio" };
    const mainLabel = (asset.view && mainLabels[asset.view.type]) || "3D";
    const tabs = UM.tabs([
      { id: "view", label: mainLabel, content: h("div", { class: "asset-tab" }, originLabel, viewHolder, exportBar) },
      { id: "refs", label: `Referências (${refs.length})`, content: refsBox },
      { id: "objects", label: `Objetos (${asset.exports.length})`, content: objects },
      { id: "props", label: "Propriedades", content: propsHolder },
    ], { initial: "view" });

    if (!asset.view && refs.length) {
      const first = refs.find((item) => item.class === "SkeletalMesh" || item.class === "StaticMesh") || refs[0];
      openRef(first);
    }
    return { el: h("div", { class: "asset-root" }, tabs.el), dispose };
  };
})();
