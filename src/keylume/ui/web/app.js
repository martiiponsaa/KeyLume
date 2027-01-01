"use strict";
// En su propio ámbito: pywebview inyecta variables globales que chocarían con estas.
{
const $ = (id) => document.getElementById(id);
const LEGENDS = {
  ESC: "Esc", PRINT_SCREEN: "ImpP", INSERT: "Ins", DELETE: "Supr", BACKSPACE: "←", TAB: "Tab",
  ENTER: "Intro", CAPS_LOCK: "Bloq", LSHIFT: "Mayús", RSHIFT: "Mayús", LCTRL: "Ctrl", RCTRL: "Ctrl",
  LWIN: "Win", LALT: "Alt", RALT: "AltGr", FN: "Fn", SPACE: "", UP: "↑", DOWN: "↓", LEFT: "←",
  RIGHT: "→", NUM_LOCK: "Num", NUM_DIVIDE: "/", NUM_MULTIPLY: "*", NUM_MINUS: "−", NUM_PLUS: "+",
  NUM_ENTER: "Intro", NUM_PERIOD: ".",
};
let api, data, state = null, current = null, calibrating = false;
const keys = {};

/** Crea un elemento: el("p", {class: "x", onclick: f}, hijo, "texto") */
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) {
    if (name.startsWith("on")) node[name] = value;
    else if (value === true) node.setAttribute(name, "");
    else if (value !== false && value != null) node.setAttribute(name, value);
  }
  node.append(...children.filter((c) => c != null));
  return node;
}
const button = (text, onclick, cls = "") => el("button", { class: `button ${cls}`, onclick }, text);
function toggle(checked, label, onchange) {
  const node = el("button", { class: "switch", role: "switch", "aria-checked": String(checked), "aria-label": label });
  node.onclick = () => {
    const next = node.getAttribute("aria-checked") !== "true";
    node.setAttribute("aria-checked", String(next));
    onchange(next);
  };
  return node;
}
const setText = (node, text) => { if (node.textContent !== text) node.textContent = text; };

const ICONS = {
  collapse: "M4 5h16v14H4zM9 5v14",
  back: "M14.5 6l-6 6 6 6",
  modules: "M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z",
  home: "M4 11l8-7 8 7v9h-5v-6H9v6H4z",
  progress: "M3 9h18v6H3zM6 12h6",
  battery: "M3 8h15v8H3zM21 11v2M6 11v2M9 11v2M12 11v2",
  pomodoro: "M12 6a7.5 7.5 0 1 0 0 15 7.5 7.5 0 0 0 0-15zM12 10v4l2.5 1.5M9.5 3h5",
  timer: "M7 3h10M7 21h10M8 3v4l4 5 4-5V3M8 21v-4l4-5 4 5v4",
  locks: "M6 11h12v9H6zM8.5 11V8a3.5 3.5 0 0 1 7 0v3",
  idle: "M19.5 14.5A8 8 0 1 1 9.5 4.5a6.5 6.5 0 0 0 10 10z",
  module: "M5 5h14v14H5zM9 12h6",
  keyboard: "M3 6h18v12H3zM7 10h.01M11 10h.01M15 10h.01M8 14h8",
  settings: "M4 7h9M17 7h3M4 17h3M11 17h9M15 5v4M9 15v4",
};
function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  path.setAttribute("d", ICONS[name] ?? ICONS.module);
  svg.append(path);
  return svg;
}

/* --- Teclado en vivo --- */
function buildKeyboard() {
  for (const [id, x, y, w] of data.layout.keys) {
    const legend = LEGENDS[id] ?? data.legends[id] ?? id.replace("NUM_", "");
    const node = el("button", {
      class: `key ${legend.length > 2 ? "small" : ""}`, tabindex: -1, "aria-label": legend || "Espacio",
      style: `--x:${x};--y:${y};--w:${w}`,
      onclick: () => calibrating && answer(() => api.calibration_pick(id)),
    }, el("span", {}, legend));
    keys[id] = node;
    $("keys").append(node);
  }
}
function paintKeyboard() {
  for (const [id, node] of Object.entries(keys)) {
    const hex = (!calibrating && state.colors[id]) || "#000000";
    if (node.dataset.hex !== hex) {
      node.dataset.hex = hex;
      const rgb = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
      const peak = Math.max(...rgb);
      node.classList.toggle("lit", peak > 0);
      // Tono puro e intensidad por separado: un LED tenue sigue siendo de su color.
      node.style.setProperty("--c", peak ? `rgb(${rgb.map((c) => Math.round(c / peak * 255))})` : "transparent");
      node.style.setProperty("--i", peak ? Math.sqrt(peak / 255).toFixed(2) : 0);
    }
    node.classList.toggle("done", calibrating && state.calibration.assigned.includes(id));
  }
}
/** Atenúa las teclas que el módulo abierto no usa. */
function showZone(zone) {
  $("keys").classList.toggle("zone", Boolean(zone?.length) && !calibrating);
  for (const [id, node] of Object.entries(keys)) node.classList.toggle("in", Boolean(zone?.includes(id)));
}

/* --- Barra lateral --- */
function buildSidebar() {
  const item = (id, name, symbol) => el("button", {
    class: "nav", id: `nav-${id}`, "aria-label": name, onclick: () => select(id),
  }, icon(symbol), el("span", {}, name));
  $("nav").replaceChildren(
    item("home", "Inicio", "home"),
    item("modules", "Módulos", "modules"),
    el("div", { class: "spring" }),
    item("keyboard", "Teclado", "keyboard"),
    item("settings", "Ajustes", "settings"));
  $("back").append(icon("back"), "Módulos");
  $("back").onclick = () => { const from = current; select("modules"); document.querySelector(`[data-tile="${from}"] .tile-open`)?.focus(); };
  $("collapse").append(icon("collapse"), el("span", {}, "Contraer"));
  $("collapse").onclick = () => {
    const collapsed = !$("side").classList.contains("collapsed");
    collapseSidebar(collapsed);
    api.set_sidebar(collapsed);
  };
  collapseSidebar(data.sidebar_collapsed);
}
function collapseSidebar(collapsed) {
  $("side").classList.toggle("collapsed", collapsed);
  $("collapse").setAttribute("aria-expanded", String(!collapsed));
  $("collapse").setAttribute("aria-label", collapsed ? "Desplegar la barra" : "Contraer la barra");
  // Contraída solo quedan los iconos: el nombre sale al pasar el ratón.
  for (const node of document.querySelectorAll(".nav")) node.title = collapsed ? node.getAttribute("aria-label") : "";
}

/* --- Páginas --- */
const PAGES = {
  home: { title: "Inicio", build: homePage },
  modules: { title: "Módulos", build: modulesPage, plain: true },
  keyboard: { title: "Teclado", build: keyboardPage },
  settings: { title: "Ajustes", build: settingsPage, plain: true },
};
const moduleOf = (id) => data.modules.find((m) => m.id === id);
function select(id) {
  current = id;
  buildPage();
  $("page").scrollTop = 0;
}
function buildPage() {
  const module = moduleOf(current);
  const page = PAGES[current];
  for (const node of $("nav").querySelectorAll(".nav")) {
    if (node.id === `nav-${module ? "modules" : current}`) node.setAttribute("aria-current", "page");
    else node.removeAttribute("aria-current");
  }
  $("back").hidden = !module;
  setText($("title"), module?.name ?? page.title);
  $("title-switch").replaceChildren(...(module ? [moduleSwitch(module)] : []));
  $("stage").hidden = Boolean(page?.plain);
  showZone(module?.zone);
  $("page").replaceChildren(...(module ? modulePage(module) : page.build()).filter(Boolean));
  refreshPage();
}
function moduleSwitch(module) {
  const node = toggle(false, `Activar ${module.name}`, (on) => api.set_enabled(module.id, on));
  node.dataset.module = module.id;
  return node;
}
const actionButton = (module, action, index) => {
  const node = button(action.label, () => api.act(module.id, index));
  node.dataset.needs = module.id;
  return node;
};

function homePage() {
  return [
    el("div", { class: "field", id: "uncalibrated", hidden: true },
      el("div", {}, "Falta calibrar el teclado", el("small", {}, "Sin calibrar, las luces pueden salir en teclas equivocadas.")),
      button("Calibrar teclado", startCalibration, "strong")),
    el("h2", {}, "Módulos activos"),
    ...data.modules.map((module) => el("div", { class: "module", "data-needs": module.id },
      el("button", { class: "open", "aria-label": `Ajustes de ${module.name}`, onclick: () => select(module.id) },
        icon(module.id), el("span", {}, module.name, el("small", { "data-summary": module.id }))),
      ...module.actions.map((a, i) => (a.quick ? actionButton(module, a, i) : null)))),
    el("p", { id: "none-active", hidden: true }, "No hay ningún módulo activo. Actívalos en Módulos."),
  ];
}
/** Una tarjeta por módulo: crece sin ocupar sitio en la barra lateral. */
function modulesPage() {
  return [
    el("div", { class: "tiles" }, ...data.modules.map((module) => el("div", { class: "tile", "data-tile": module.id },
      icon(module.id), moduleSwitch(module),
      el("button", { class: "tile-open", "aria-label": `Ajustes de ${module.name}`, title: module.description, onclick: () => select(module.id) },
        module.name, el("small", { "data-summary": module.id }))))),
  ];
}
function modulePage(module) {
  const basic = module.fields.filter((f) => !f.advanced);
  const colors = basic.filter((f) => f.kind === "color");
  const hotkeys = basic.filter((f) => f.kind === "hotkey");
  const options = basic.filter((f) => f.kind !== "color" && f.kind !== "hotkey");
  const advanced = module.fields.filter((f) => f.advanced);
  return [
    el("p", {}, module.description),
    el("p", { class: "notice", id: "notice", hidden: true }),
    module.actions.length ? el("div", { class: "row" }, ...module.actions.map((a, i) => actionButton(module, a, i))) : null,
    colors.length ? el("h2", {}, "Colores") : null,
    colors.length ? el("div", { class: "colors" }, ...colors.map((f) => swatch(module, f))) : null,
    ...group("Opciones", module, options),
    ...group("Atajos", module, hotkeys),
    el("h2", {}, "Más"),
    advanced.length ? el("details", {}, el("summary", {}, "Ajustes avanzados"), ...advanced.map((f) => field(module, f))) : null,
    row("Valores de fábrica", "Deshace todos los cambios de este módulo.", button("Restaurar", () => restore(module))),
  ];
}
const group = (title, source, fields) =>
  fields.length ? [el("h2", {}, title), ...fields.map((f) => field(source, f))] : [];
const general = (name) => field(data.general, data.general.fields.find((f) => f.name === name));

function keyboardPage() {
  return [
    general("base_color"),
    row("Calibración", "Enseña a KeyLume qué luz corresponde a cada tecla. Son unos cinco minutos.",
      button("Calibrar teclado", startCalibration)),
  ];
}
function settingsPage() {
  return [
    el("h2", {}, "Arranque"),
    data.autostart === null ? null : row("Iniciar con Windows", "Arranca en segundo plano, sin abrir esta ventana.",
      toggle(data.autostart, "Iniciar con Windows", (on) => { data.autostart = on; api.set_autostart(on); })),
    general("launch_steelseries"),
    el("h2", {}, "Configuración"),
    row("Archivo de configuración", "Aquí están todas las opciones, incluidas las menos habituales.",
      button("Abrir carpeta", () => api.open_config_folder())),
    row("Valores de fábrica", "Restaura el arranque de SteelSeries GG y el color de las teclas sin usar. No toca los módulos.",
      button("Restaurar", () => restore(data.general))),
    row("Versión", "", el("span", {}, data.version)),
  ];
}
async function restore(source) {
  const result = await api.reset(source.id);
  if (!result.values) return;
  source.values = result.values;
  buildPage();
}

/** Pone al día lo que cambia solo, sin reconstruir la página. */
function refreshPage() {
  if (!state) return;
  for (const [id, info] of Object.entries(state.modules)) {
    const running = info.state === "running";
    document.querySelector(`[data-tile="${id}"]`)?.classList.toggle("running", running);
    for (const node of document.querySelectorAll(`[data-module="${id}"]`)) node.setAttribute("aria-checked", String(running));
    for (const node of document.querySelectorAll(`[data-needs="${id}"]`)) node.hidden = !running;
    for (const node of document.querySelectorAll(`[data-summary="${id}"]`)) {
      setText(node, running ? info.summary : info.state === "failed" ? "Ha fallado" : "Desactivado");
    }
  }
  if ($("none-active")) $("none-active").hidden = Object.values(state.modules).some((m) => m.state === "running");
  if ($("uncalibrated")) $("uncalibrated").hidden = state.calibrated;
  const info = state.modules[current];
  if (!info) return;
  const text = info.state === "failed" ? "Este módulo ha fallado y se ha parado. Vuelve a activarlo para reintentarlo." : info.notice;
  $("notice").hidden = !text;
  setText($("notice"), text);
}

/* --- Ajustes --- */
const row = (title, description, control) =>
  el("div", { class: "field" }, el("div", {}, title, description ? el("small", {}, description) : null), control);

async function save(source, name, value, node) {
  const result = await api.update(source.id, { [name]: value });
  const holder = node?.closest(".field");
  holder?.querySelector(".error")?.remove();
  node?.removeAttribute("aria-invalid");
  if (result.values) { source.values = result.values; return true; }
  node?.setAttribute("aria-invalid", "true");
  holder?.append(el("p", { class: "error", role: "alert" }, result.errors[name] ?? "Este valor no es válido."));
  return false;
}
function colorInput(source, f) {
  let timer;
  return el("input", {
    type: "color", value: source.values[f.name], "aria-label": f.title,
    oninput: (event) => { // se ve en el teclado mientras se elige
      clearTimeout(timer);
      const value = event.target.value;
      timer = setTimeout(() => save(source, f.name, value), 80);
    },
  });
}
const swatch = (source, f) => el("label", { class: "swatch" }, colorInput(source, f), f.title);
function field(source, f) {
  let control;
  if (f.kind === "switch") control = toggle(source.values[f.name], f.title, (on) => save(source, f.name, on));
  else if (f.kind === "color") control = colorInput(source, f);
  else if (f.kind === "hotkey") control = hotkey(source, f);
  else if (f.kind === "time") {
    control = el("input", {
      type: "time", value: source.values[f.name], "aria-label": f.title,
      onchange: () => save(source, f.name, control.value, control),
    });
  } else {
    const input = el("input", {
      type: "number", value: source.values[f.name], min: f.min, max: f.max, step: f.integer ? 1 : "any",
      "aria-label": f.title,
      onchange: () => save(source, f.name, input.value === "" ? null : Number(input.value), input),
    });
    control = el("div", { class: "number" }, input, el("span", {}, f.unit));
  }
  return row(f.title, f.description, control);
}

const NAMED = { Space: "space", PageUp: "pageup", PageDown: "pagedown", End: "end", Home: "home", ArrowLeft: "left",
  ArrowUp: "up", ArrowRight: "right", ArrowDown: "down", Insert: "insert", Delete: "delete", Pause: "pause" };
const PRETTY = { ctrl: "Ctrl", alt: "Alt", shift: "Mayús", win: "Win", space: "Espacio" };
const pretty = (combo) => combo.split("+").map((p) => PRETTY[p] ?? p.toUpperCase()).join(" + ");
function hotkey(source, f) {
  const node = el("button", { class: "hotkey", "aria-label": f.title }, pretty(source.values[f.name]));
  const stop = () => { node.classList.remove("listening"); node.onkeydown = null; node.onblur = null; setText(node, pretty(source.values[f.name])); };
  node.onclick = () => {
    node.classList.add("listening");
    setText(node, "Pulsa el atajo…");
    node.onblur = stop;
    node.onkeydown = async (event) => {
      event.preventDefault();
      if (event.code === "Escape") return stop();
      const key = NAMED[event.code] ?? event.code.match(/^(?:Key|Digit)(\w)$/)?.[1].toLowerCase() ?? event.code.match(/^F\d+$/)?.[0].toLowerCase();
      if (!key) return;
      const mods = [event.ctrlKey && "ctrl", event.altKey && "alt", event.shiftKey && "shift", event.metaKey && "win"].filter(Boolean);
      if (!mods.some((m) => m !== "shift")) return setText(node, "Añade Ctrl o Alt");
      await save(source, f.name, [...mods, key].join("+"), node);
      stop();
    };
  };
  return node;
}

/* --- Calibración --- */
let pendingCtrl = null, busy = false;
async function startCalibration() { await api.calibration_start(); await refresh(); }
async function answer(send) {
  if (busy) return;
  busy = true;
  try { await send(); await refresh(); } finally { busy = false; }
}
const press = (code) => answer(() => api.calibration_press(code));
function onCalibrationKey(event) {
  if (!calibrating) return;
  event.preventDefault();
  event.stopPropagation();
  if (event.type === "keyup") { // Impr Pant solo avisa al soltarla
    if (event.code === "PrintScreen") press(event.code);
    return;
  }
  if (event.repeat || event.code === "PrintScreen") return;
  // AltGr llega como Ctrl izquierdo seguido de Alt derecho.
  if (event.code === "ControlLeft") {
    pendingCtrl = setTimeout(() => { pendingCtrl = null; press("ControlLeft"); }, 60);
    return;
  }
  if (event.code === "AltRight") { clearTimeout(pendingCtrl); pendingCtrl = null; }
  press(event.code);
}
for (const type of ["keydown", "keyup"]) window.addEventListener(type, onCalibrationKey, true);
$("calibration-none").onclick = () => answer(() => api.calibration_pick(null));
$("calibration-back").onclick = () => answer(() => api.calibration_back());
$("calibration-cancel").onclick = () => answer(() => api.calibration_cancel());

function showCalibration() {
  const session = state.calibration;
  if (Boolean(session) !== calibrating) {
    calibrating = Boolean(session);
    $("calibration").hidden = !calibrating;
    $("page").hidden = calibrating;
    $("side").hidden = calibrating; // a mitad de calibración no hay adónde ir
    $("title-switch").hidden = calibrating;
    if (calibrating) $("back").hidden = true;
    $("pause").hidden = calibrating;
    $("keys").classList.toggle("calibrating", calibrating);
    document.activeElement?.blur();
    if (calibrating) {
      $("stage").hidden = false;
      setText($("title"), "Calibración");
      showZone(null);
    } else select("keyboard");
  }
  if (!session) return;
  $("calibration-bar").style.width = `${session.position / session.total * 100}%`;
  setText($("calibration-count"), `${session.position + 1} de ${session.total}`);
  $("calibration-back").disabled = session.position === 0;
}

/* --- Estado --- */
async function refresh() {
  state = await api.state();
  if (state.view === "calibration") { await api.calibration_start(); state = await api.state(); }
  showCalibration();
  paintKeyboard();
  $("link").classList.toggle("on", state.connected && !state.paused);
  setText($("link").lastElementChild,
    !state.connected ? `Buscando ${state.backend}…`
      : state.paused ? "En pausa: tu teclado usa su propio perfil"
      : `Conectado a ${state.backend}`);
  setText($("pause"), state.paused ? "Reanudar luces" : "Pausar luces");
  refreshPage();
}
$("pause").onclick = async () => { await api.set_paused(!state.paused); await refresh(); };

async function loop() {
  try { await refresh(); } catch (error) { console.error(error); }
  setTimeout(loop, document.hidden ? 1000 : 100);
}
async function start() {
  api = window.pywebview.api;
  data = await api.bootstrap();
  buildKeyboard();
  data.general.id = "general";
  buildSidebar();
  select("home");
  loop();
}
if (window.pywebview?.api?.bootstrap) start(); else window.addEventListener("pywebviewready", start);
}
