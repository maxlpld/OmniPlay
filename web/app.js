"use strict";
const $ = (s) => document.querySelector(s),
  main = $("#main"),
  modal = $("#modal");
const token =
  location.hash.slice(1) || sessionStorage.getItem("omni-token") || "";
if (location.hash) {
  sessionStorage.setItem("omni-token", token);
  history.replaceState(null, "", location.pathname);
}
const brandIcon = $("#brand-icon");
brandIcon.addEventListener("error", () => {
  brandIcon.hidden = true;
});
if (brandIcon.complete && !brandIcon.naturalWidth) brandIcon.hidden = true;
let state = { games: [], systems: {}, active: null },
  view = "home",
  filter = "all",
  query = "",
  favorites = false,
  engineCache = [],
  lastInstall = "",
  busy = false,
  demo = null,
  toastTimer,
  pollTimer;
const esc = (s) =>
  String(s ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
async function api(path, body) {
  const r = await fetch("/api/" + path, {
    method: body === undefined ? "GET" : "POST",
    headers: { "X-Omni-Token": token, "Content-Type": "application/json" },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  });
  let d = await r.json();
  if (!r.ok) throw Error(d.error || "Request failed");
  return d;
}
function toast(msg) {
  const e = $("#toast");
  (modal.open ? modal : document.body).append(e);
  e.textContent = msg;
  e.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (e.hidden = true), 5500);
}
const covers = new Map();
async function loadCover(id, attempt = 0) {
  const response = await fetch("/api/cover/" + encodeURIComponent(id), {
    headers: { "X-Omni-Token": token },
  });
  if (response.status === 200)
    return URL.createObjectURL(await response.blob());
  if (response.status === 202 && attempt < 16) {
    await new Promise((resolve) => setTimeout(resolve, 1200));
    return loadCover(id, attempt + 1);
  }
  return null;
}
const visible = new IntersectionObserver((entries) => {
  for (const { target, isIntersecting } of entries) {
    if (!isIntersecting) continue;
    visible.unobserve(target);
    const id = target.dataset.cover;
    if (!covers.has(id) && covers.size > 96) {
      const oldest = covers.keys().next().value;
      covers.get(oldest).then((src) => {
        if (src) URL.revokeObjectURL(src);
      });
      covers.delete(oldest);
    }
    if (!covers.has(id))
      covers.set(
        id,
        loadCover(id).catch(() => null),
      );
    covers.get(id).then((src) => {
      if (src && target.isConnected) {
        const img = new Image();
        img.alt = "";
        img.src = src;
        img.onload = () => {
          const ratio = img.naturalWidth / img.naturalHeight;
          img.className = "cover-image";
          if (ratio >= 0.91 && ratio <= 1.1) {
            target.classList.add("square-cover");
          } else if (target.closest(".tile")) {
            const backdrop = new Image();
            backdrop.src = src;
            backdrop.alt = "";
            backdrop.setAttribute("aria-hidden", "true");
            backdrop.className = "cover-backdrop";
            target.prepend(backdrop);
          }
          target.append(img);
          target.classList.add("has-cover");
        };
      }
    });
  }
});
new MutationObserver((records) => {
  for (const r of records)
    for (const n of r.addedNodes)
      if (n.nodeType === 1) {
        if (n.matches("[data-cover]")) visible.observe(n);
        n.querySelectorAll("[data-cover]").forEach((x) => visible.observe(x));
      }
}).observe(document.body, { childList: true, subtree: true });
function action(fn) {
  return async (...args) => {
    if (busy) return;
    busy = true;
    try {
      await fn(...args);
    } catch (e) {
      toast(e.message);
    } finally {
      busy = false;
    }
  };
}
function game(id) {
  return state.games.find((g) => g.id === id);
}
const label = (g) => state.systems[g.system] || g.system;
const family = (s) =>
  ["gb", "gbc", "gba", "nds", "3ds", "psp"].includes(s)
    ? "handheld"
    : s.startsWith("ps")
      ? "playstation"
      : ["nes", "snes", "n64", "gc", "wii", "wiiu", "switch"].includes(s)
        ? "nintendo"
        : "other";
const catalog = (g) =>
  ["ps5", "xone", "series", "switch2", "vita"].includes(g.system) ||
  /\.pkg$/i.test(g.path);
const playLabel = (g) =>
  catalog(g) ? "Catalog only" : g.resume ? "▶ Resume" : "▶ Play";
const routeLabel = (g) =>
  catalog(g)
    ? "Catalog only"
    : g.route === "managed"
      ? state.cores[g.system]
        ? "RetroArch · " + state.cores[g.system].replace("_libretro", "")
        : "Core missing"
      : ["x360", "ps4", "switch"].includes(g.system)
        ? "Experimental emulator"
        : "Standalone emulator";
const art = (g, featured = false) =>
  `<div data-cover="${esc(g.id)}" class="art${featured ? " featured-cover" : ""}" data-family="${family(g.system)}"><span class="symbol">${esc(g.system.toUpperCase())}</span><span class="art-title">${esc(g.name)}</span></div>`;
const tile = (g) =>
  `<button class="tile" data-game="${g.id}">${art(g)}<div class="title">${g.favorite ? "★ " : ""}${esc(g.name)}</div><div class="sub">${esc(label(g))}</div></button>`;
const grid = (gs) =>
  gs.length
    ? `<div class="grid">${gs.map(tile).join("")}</div>`
    : `<div class="empty"><h2>No games here yet</h2><p>Import your own game files to start building your console.</p><button class="primary" data-go="import">＋ Import games</button></div>`;
const head = (a, b) =>
  `<div class="pagehead"><h1>${esc(a)}</h1><p class="muted">${esc(b)}</p></div>`;
const options = () =>
  `<option value="auto">Automatic detection</option>${Object.entries(
    state.systems,
  )
    .map(([k, v]) => `<option value="${k}">${esc(v)}</option>`)
    .join("")}`;
function openModal(html) {
  if ($("#toast")) {
    document.body.append($("#toast"));
    $("#toast").hidden = true;
  }
  $("#modalBody").innerHTML = html;
  if (!modal.open) modal.showModal();
  modal.querySelector("button:not([disabled]),input")?.focus();
}
function closeModal() {
  document.body.append($("#toast"));
  if (modal.open) modal.close();
  if (demo) {
    cancelAnimationFrame(demo.frame);
    demo = null;
  }
}
$("#closeModal").onclick = closeModal;
modal.addEventListener("close", () => {
  if (demo) {
    cancelAnimationFrame(demo.frame);
    demo = null;
  }
});
function render() {
  document
    .querySelectorAll("nav button")
    .forEach((b) => b.classList.toggle("active", b.dataset.view === view));
  if (view === "home") {
    const recent = [...state.games]
        .filter((g) => g.last_played)
        .sort((a, b) => b.last_played - a.last_played),
      g = recent[0] || state.games[0];
    main.innerHTML = `<div class="hero${g ? "" : " no-game"}"><div class="copy">${g ? `<span class="eyebrow">${g.resume ? "Continue playing" : "Featured game"}</span>` : ""}<h1>${g ? esc(g.name) : "Ready to play?"}</h1><p class="muted">${g ? esc(label(g)) : "Add your games or try a quick match with a friend."}</p><div class="actions">${g ? `<button class="primary" data-play="${g.id}" ${catalog(g) ? "disabled" : ""}>${playLabel(g)}</button><button data-game="${g.id}">Game details</button>` : '<button class="primary" data-go="import">＋ Import your first game</button><button data-demo>Try arcade demo</button>'}</div></div>${g ? art(g, true) : ""}</div>${state.games.length ? `<div class="section"><h2>${recent.length ? "Recently played" : "Your library"}</h2><small>${state.games.length} game${state.games.length === 1 ? "" : "s"}</small></div>${grid(recent.length ? recent.slice(0, 8) : state.games.slice(0, 8))}${recent.length && state.games.length > Math.min(8, recent.length) ? '<div class="section"><h2>All games</h2><button data-go="library">Browse library →</button></div>' + grid(state.games.filter((a) => !recent.slice(0, 8).includes(a)).slice(0, 8)) : ""}` : `<div class="section"><h2>Get started</h2></div><div class="actions"><button data-beacon>Add Beacon • GBA test game</button><button data-go="settings">Connect controllers</button><button data-go="engines">Set up emulators</button></div>`}`;
  } else if (view === "library") {
    main.innerHTML =
      head("Library", "All your games, across every configured system.") +
      `<div class="filters"><input id="search" placeholder="Search your library" value="${esc(query)}"><select id="filter"><option value="all">All consoles</option>${Object.entries(
        state.systems,
      )
        .map(
          ([k, v]) =>
            `<option value="${k}" ${k === filter ? "selected" : ""}>${esc(v)}</option>`,
        )
        .join(
          "",
        )}</select><button id="favFilter" aria-pressed="${favorites}">${favorites ? "★ Favorites" : "☆ Favorites"}</button><button data-go="systems">Consoles</button><button data-go="import">＋ Import games</button></div><div id="results"></div>`;
    updateResults();
    $("#search").oninput = (e) => {
      query = e.target.value;
      updateResults();
    };
    $("#filter").onchange = (e) => {
      filter = e.target.value;
      updateResults();
    };
    $("#favFilter").onclick = () => {
      favorites = !favorites;
      render();
    };
  } else if (view === "systems") {
    main.innerHTML =
      head("Consoles", "Choose a platform to browse its games.") +
      `<div class="grid">${Object.entries(state.systems)
        .map(
          ([k, v]) =>
            `<button class="systemtile" data-system="${k}"><span class="eyebrow">${esc(k.toUpperCase())}</span><strong>${esc(v)}</strong><span class="muted">${state.games.filter((g) => g.system === k).length} games</span></button>`,
        )
        .join("")}</div>`;
  } else if (view === "import") {
    main.innerHTML =
      head("Import", "Add your own game dumps from a file or a folder.") +
      `<div class="panel"><h2>Game files</h2><p class="muted">Files stay in their original location. We check file types, disc signatures and console folders. Review uncertain matches below. Keep disc companion files together.</p><div class="field"><label for="path">Game file or folder path</label><div class="inputrow"><input id="path" placeholder="/home/you/Games/example.gba"><button data-pick="file">File…</button><button data-pick="folder">Folder…</button></div></div><div class="field"><label for="system">Console</label><select id="system">${options()}</select></div><div class="actions"><button class="primary" data-import="file">Import file</button><button data-import="folder">Scan folder</button></div><p id="importResult" class="muted"></p></div><div class="panel"><h2>Game inbox</h2><p>Scanned on console startup · ${esc(state.inbox)}</p><div class="actions"><button data-inbox>Scan inbox</button><button data-beacon>Add Beacon • GBA test game</button></div><h3>Direct download</h3><p class="muted">Use a trusted HTTPS link to a single game you have permission to download. No store sign-in or archive extraction.</p><div class="field"><input id="url" placeholder="https://example.org/game.gba"><input id="sha" placeholder="Optional SHA-256 checksum"><button data-download>Download to inbox</button></div><p id="job">${esc(state.job?.message)}</p></div><div class="panel" id="review">${review()}</div>`;
  } else if (view === "engines") {
    main.innerHTML =
      head(
        "Engines",
        "Main consoles install automatically. Some games need your BIOS, keys or firmware.",
      ) +
      `<div class="panel"><div class="actions"><button data-defaults>Set up private engines</button><button data-refresh-engines>Refresh</button><button data-log="install">Installation log</button></div><div id="installStatus"></div><div id="engineRows">${engineRows()}</div></div>`;
    updateInstall();
  } else if (view === "settings") {
    main.innerHTML =
      head("Settings", "Switch screens, pair controllers and manage updates.") +
      `<div class="panel" id="updates"></div><div class="panel"><h2>Play space</h2><p id="pads"></p><div class="actions"><button data-panel="bluetooth">Pair controllers</button><button data-wii-settings>Wii Remotes</button><button data-ds-settings>DS &amp; 3DS screens</button><button data-panel="display">Move to next display</button><button data-tv>TV layout · ${tv() ? "On" : "Off"}</button><button data-fullscreen>Switch desktop / console</button><button data-demo>Play arcade demo</button></div><p class="muted">Press a button on each pad. The first two control the arcade demo. Assign multiplayer ports in each emulator.</p></div><div class="panel"><h2>RetroArch picture</h2><p>Applies at next managed launch. Original aspect ratio and VSync stay enabled.</p><div class="actions">${["sharp", "pixel", "soft"].map((v, i) => `<button data-profile="${v}" class="${state.profile === v ? "primary" : ""}">${["Sharp fit", "Integer scale", "Smooth fit"][i]}</button>`).join("")}</div></div><div class="panel"><h2>Keyboard</h2><p>Tab or arrows move focus. Enter selects, Esc goes back, and F11 switches window mode. In managed games use arrows to move, X/Z for A/B, S/A for X/Y, Q/W for L/R, Enter for Start and Right Shift for Select. F1 opens the game menu. Esc exits. In DeSmuME, I/J/K/L moves the stylus and Space taps.</p></div><div class="panel"><h2>Diagnostics</h2><p class="muted">Engine logs, game launch state and version ${esc(state.version)}.</p><div class="actions"><button data-go="engines">Manage engines</button><button data-log="game">Last game log</button><button data-log="install">Engine install log</button><button data-quit>Quit OMNIS</button><button data-uninstall class="danger">Uninstall OMNIS…</button></div></div>`;
  }
}
function preferenceSelect(id, title, options, current) {
  return `<label class="play-field" for="${id}"><span>${title}</span><select id="${id}">${options
    .map(
      ([key, label]) =>
        `<option value="${esc(key)}" ${String(key) === String(current) ? "selected" : ""}>${esc(label)}</option>`,
    )
    .join("")}</select></label>`;
}

function dualScreenSettings() {
  const settings = state.play_settings;
  const displays = state.displays || [];
  const external = displays.filter(
    (screen) =>
      !/^(eDP|LVDS|DSI)(-|\d|$)/i.test(screen.name) &&
      (displays.length === 2 ||
        /^(HDMI|DisplayPort|DP|DVI|VGA|USB-C)(-|\d|$)/i.test(screen.name)),
  );
  const tvOptions = [["", "Automatic · one external display"]];
  for (const display of external)
    tvOptions.push([
      display.name,
      `${display.label} · ${display.rect[2]}×${display.rect[3]}`,
    ]);
  if (
    settings.tv &&
    !external.some((display) => display.name === settings.tv)
  ) {
    tvOptions.push([settings.tv, `${settings.tv} (disconnected)`]);
  }
  openModal(`
    <h2>DS &amp; 3DS screens</h2>
    ${preferenceSelect(
      "ds-device",
      "Device",
      [
        ["pc", "Desktop or laptop"],
        ["rog-ally", "ASUS ROG Ally"],
        ["handheld", "Other Linux handheld"],
      ],
      settings.device,
    )}
    ${preferenceSelect(
      "ds-layout",
      "On one display",
      [
        ["auto", "Automatic · fit the display"],
        ["top", "Larger top screen"],
        ["bottom", "Larger touch screen"],
        ["equal", "Side by side · balanced"],
        ["stacked", "Stacked"],
      ],
      settings.layout,
    )}
    ${preferenceSelect(
      "ds-dock",
      "When a TV is active",
      [
        ["split", "Top on TV · touch on handheld"],
        ["tv", "Both screens on TV"],
        ["handheld", "Both on handheld"],
      ],
      settings.dock,
    )}
    ${preferenceSelect("ds-tv", "TV connector", tvOptions, settings.tv)}
    <label class="play-field" for="ds-ratio"><span>3DS size ratio</span><input id="ds-ratio" type="number" min="1" max="4" step="0.25" value="${esc(settings.ratio)}"></label>
    <p class="muted">melonDS provides balanced and emphasized screen sizes. Azahar also supports a size ratio. Choose Extend in Linux display settings for split mode. Close the game before docking or undocking. Changes apply when you next launch.</p>
    <button class="primary" data-save-screens>Save screen settings</button>`);
}

function wiiRemoteSettings() {
  const settings = state.play_settings;
  openModal(`
    <h2>Wii Remotes &amp; accessories</h2>
    ${preferenceSelect(
      "wii-remotes",
      "Real Wii Remotes",
      [
        [0, "Use Dolphin's existing setup"],
        [1, "Player 1"],
        [2, "Players 1–2"],
        [3, "Players 1–3"],
        [4, "Players 1–4"],
      ],
      settings.remotes,
    )}
    ${preferenceSelect(
      "wii-sensor",
      "Sensor bar position",
      [
        ["above", "Above the screen"],
        ["below", "Below the screen"],
      ],
      settings.sensor,
    )}
    <label class="play-field" for="wii-board"><span>Real Wii Balance Board</span><input type="checkbox" id="wii-board" ${settings.balance ? "checked" : ""}></label>
    <button class="primary" data-save-wii>Save Wii settings</button>
    <h3>Connect and play</h3>
    <ol>
      <li><strong>Built-in Bluetooth.</strong> Turn on Bluetooth in Linux. Save your remote count here, launch a Wii game, and press the red SYNC button under the Wii Remote’s battery cover. Wait for a player LED to settle. Repeat for each remote. Dolphin handles the connection.</li>
      <li><strong>USB DolphinBar.</strong> Plug it in and select mode 4. Press SYNC on the DolphinBar and the Wii Remote. Save your remote count here and launch the game.</li>
      <li><strong>Pointing.</strong> Center a powered infrared sensor bar above or below the screen you are playing on. A regular USB sensor bar provides light only. Your Wii Remote still connects by Bluetooth. Use a powered bar for pointing. Candle flames can emit infrared light and can interfere with tracking.</li>
      <li><strong>Extensions.</strong> Plug the Nunchuk, Classic Controller or external MotionPlus directly into the Wii Remote. The Wii Remote Plus already has MotionPlus. For a supported Balance Board game, enable the board above, launch the game and press the board’s SYNC button.</li>
    </ol>
    <p class="muted">Use the wrist strap and clear space around you. If discovery fails, close other Bluetooth controller apps, check the batteries and retry SYNC. Some adapters and third-party remotes require Dolphin’s Bluetooth passthrough setup.</p>`);
}

function syncScreen() {
  let layout = "auto";
  try {
    layout = localStorage.getItem("layout") || "auto";
  } catch {}
  document.body.classList.toggle(
    "tv",
    layout === "tv" ||
      (layout === "auto" && state.external && state.window_mode === "console"),
  );
  const lounge = state.window_mode === "console";
  document.body.classList.toggle("console-mode", lounge);
  $('[data-view="home"]').textContent = lounge ? "Play" : "Home";
  if ($("[data-tv]"))
    $("[data-tv]").textContent =
      "Layout · " + layout + " (" + (tv() ? "TV" : "handheld") + ")";
}
function tv() {
  return document.body.classList.contains("tv");
}
function review() {
  return (
    `<h2>Review · ${state.review.length}</h2>` +
    state.review
      .slice(0, 30)
      .map(
        (r, i) =>
          `<div class="engine-row"><div>${esc(r.path)}</div><div class="actions">${r.choices.map((k) => `<button data-review="${i}" data-choice="${k}">${esc(state.systems[k])}</button>`).join("")}<button data-dismiss="${i}">Skip</button></div></div>`,
      )
      .join("")
  );
}
let limit = 60;
function updateResults() {
  const q = query.trim().toLowerCase();
  const found = state.games.filter(
    (g) =>
      (filter === "all" || g.system === filter) &&
      (!favorites || g.favorite) &&
      (g.name + " " + label(g)).toLowerCase().includes(q),
  );
  $("#results").innerHTML =
    grid(found.slice(0, limit)) +
    (found.length > limit ? "<button data-more>Show more</button>" : "");
}
function engineRows() {
  return (
    `<h2>Managed RetroArch</h2><p class="muted">${
      Object.keys(state.cores || {})
        .map((k) => esc(state.systems[k]))
        .join(" · ") || "No native cores detected."
    }</p><p>Start + Select opens the pause menu. Quit RetroArch normally for auto-resume.</p><h2>Standalone emulators</h2>` +
    (engineCache.length
      ? engineCache
          .map(
            (e) =>
              `<div class="engine-row"><div><h3>${esc(e.name)}</h3><div class="sub">${esc(e.note)} · <span class="${e.ready ? "ready" : "warn"}">${esc(e.mode)}</span></div></div><div class="actions">${e.installable && e.mode !== "private" && e.mode !== "custom" ? `<button class="primary" data-install="${e.id}">${e.ready ? "Install privately" : "Install"}</button>` : ""}<button data-override="${e.id}">Executable…</button></div></div>`,
          )
          .join("")
      : '<p class="muted">Checking available engines…</p>')
  );
}
async function refreshEngines() {
  engineCache = await api("engines");
  if (view === "engines") $("#engineRows").innerHTML = engineRows();
}
function go(v) {
  closeModal();
  view = v;
  render();
  syncScreen();
  updateInstall();
  if (v === "engines") refreshEngines().catch((e) => toast(e.message));
  window.scrollTo(0, 0);
  main.querySelector("button:not(:disabled)")?.focus({ preventScroll: true });
}
function updateInstall() {
  const i = state.install,
    u = state.update || {},
    tasks = $("#tasks");
  const progress = (n) =>
    `<progress max="100" value="${Number(n) || 0}"></progress>`;
  const updateButton = `<button data-upgrade class="primary">Update & restart</button>`;
  const setup = i?.running
    ? `<strong>Setting up consoles</strong> ${esc(i.engine)} ${progress(i.percent)} <button data-log="install">Log</button>`
    : i?.code
      ? `<strong>${esc(i.engine)}</strong> <button data-defaults>Retry setup</button><button data-log="install">Log</button>`
      : "";
  let banner = setup;
  if (!banner && u.phase === "available")
    banner = esc(u.message) + " " + updateButton;
  if (
    !banner &&
    ["working", "restart"].includes(u.phase) &&
    u.message !== "Checking for updates"
  )
    banner = esc(u.message) + progress(u.percent);
  if (tasks && tasks.innerHTML !== banner) {
    tasks.innerHTML = banner;
    tasks.hidden = !banner;
  }
  if ($("#installStatus")) $("#installStatus").textContent = i?.engine || "";
  const card = $("#updates");
  if (card) {
    const html = `<h2>OMNIS ${esc(state.version)}</h2><p>${esc(u.message || "Ready")}</p>${u.phase === "working" ? progress(u.percent) : ""}<div class="actions">${u.phase === "available" ? updateButton : ""}<button data-check ${u.phase === "working" ? "disabled" : ""}>Check for updates</button><button data-log="update">Update log</button></div>`;
    if (card.innerHTML !== html) card.innerHTML = html;
  }
}
let pickerMode,
  listing,
  bluetoothList = [];
async function browse(mode, path = "") {
  pickerMode = mode;
  listing = await api("browse", { path, exe: mode === "exe" });
  openModal(
    `<h2>${mode === "folder" ? "Choose folder" : "Choose file"}</h2><p>${esc(listing.path)}</p><div class="actions"><button data-up>↑ Parent</button><button data-home-dir>Home</button>${mode === "folder" ? '<button class="primary" data-here>Use this folder</button>' : ""}</div><div class="files">${listing.items.map((f, i) => (f.folder || mode !== "folder" ? `<button data-entry="${i}">${f.folder ? "▸ " : ""}${esc(f.name)}</button>` : "")).join("")}</div>`,
  );
}
function picked(path) {
  if (pickerMode === "exe") {
    dismissPicker();
    $("#exe").value = path;
  } else {
    closeModal();
    $("#path").value = path;
  }
}
let overrideId;
function overrideBox(id) {
  overrideId = id;
  const eng = engineCache.find((x) => x.id === id);
  openModal(
    `<h2>${esc(eng.name)}</h2><p>Choose only a trusted program. Clear the path to use automatic setup.</p><div class="field"><input id="exe" value="${esc(eng.custom)}"></div><button data-pick-exe>Browse</button><button class="primary" data-save-exe="${id}">Save</button>`,
  );
}
function dismissPicker() {
  overrideBox(overrideId);
}
async function pair(address) {
  openModal(
    '<h2>Controllers</h2><p id="pairing">' +
      (address
        ? "Connecting…"
        : "Searching nearby · put your controller in pairing mode") +
      "</p>",
  );
  try {
    const result = await api("bluetooth", { address });
    if (!$("#pairing")) return;
    if (result.connected) {
      closeModal();
      toast("Connected. Press a controller button.");
      return;
    }
    bluetoothList = result.devices;
    openModal(
      `<h2>Pair a controller</h2><p>Choose your controller to pair, trust and connect it. Only select a device you recognize.</p><div class="files">${bluetoothList.map((x, i) => `<button data-bt="${i}">${esc(x.name)} · ${esc(x.address)}</button>`).join("")}<button data-panel="bluetooth">Search again</button></div>`,
    );
  } catch (e) {
    if ($("#pairing")) $("#pairing").textContent = e.message;
  }
}
function updateRunning() {
  const el = $("#running"),
    g = game(state.active);
  const runningKey = g ? g.id + (state.play_hint || "") : "";
  if (el.dataset.active === runningKey) return;
  el.dataset.active = runningKey;
  el.hidden = !g;
  el.innerHTML = g
    ? `<span><span class="ready">●</span> Running: <strong>${esc(g.name)}</strong> · ${state.managed ? "Start + Select for menu · Quit RetroArch to save" : "Save and exit the emulator to switch games."} ${esc(state.play_hint || "")}</span><button class="danger" data-stop>Force stop…</button>`
    : "";
}
async function refresh(renderPage = false) {
  const prev = state.active,
    old = state.install;
  state = await api("state");
  if ($("#job")) $("#job").textContent = state.job?.message || "";
  if (
    $("#review") &&
    document.activeElement?.closest("#review") == null &&
    $("#review").innerHTML !== review()
  )
    $("#review").innerHTML = review();
  $("#version").textContent = state.version;
  syncScreen();
  updateRunning();
  updateInstall();
  if (renderPage || prev !== state.active) {
    if (["home", "library", "systems"].includes(view)) {
      render();
      if (!modal.open)
        main
          .querySelector("button:not(:disabled)")
          ?.focus({ preventScroll: true });
    }
    if (prev && !state.active) {
      let x = state.last_exit;
      toast(
        x && x.code !== 0
          ? "Game closed (exit " +
              x.code +
              "). Check the game log if unexpected."
          : x?.saved
            ? "Resume point saved."
            : x?.saved === false
              ? "No new resume file detected. Check the game log."
              : "Returned to OMNIS.",
      );
    }
  }
  if (
    old?.running &&
    state.install &&
    !state.install.running &&
    view === "engines"
  )
    await refreshEngines();
}
async function poll() {
  if (busy) return;
  const info = await api("status");
  if (busy) return;
  state.update = info.update;
  state.displays = info.displays;
  state.play_hint = info.play_hint;
  updateRunning();
  if (info.install?.running && state.install?.running)
    state.install = info.install;
  updateInstall();
  if (info.external !== state.external) {
    state.external = info.external;
    syncScreen();
  }
  if (
    info.stamp !== state.stamp ||
    info.active !== state.active ||
    info.install?.running !== state.install?.running ||
    info.install?.code !== state.install?.code ||
    info.job?.running !== state.job?.running
  ) {
    await refresh(true);
  } else if ($("#job")) $("#job").textContent = info.job?.message || "";
}
function details(id) {
  const g = game(id);
  if (!g) return;
  openModal(
    `<div class="eyebrow">${esc(label(g))}</div><h2>${esc(g.name)}</h2>${art(g)}<p class="muted">${esc(g.path)}</p><p>${Math.floor(g.seconds / 60)} min played · ${esc(routeLabel(g))}</p>${g.route === "managed" ? '<p class="muted">Start + Select pauses in the quick menu. Quit RetroArch normally to save. Keep in-game saves too.</p>' : ""}<div class="actions"><button class="primary" data-play="${id}" ${catalog(g) ? "disabled" : ""}>${playLabel(g)}</button>${g.resume ? `<button data-cold="${id}">Start fresh…</button>` : ""}${state.supported?.[g.system] ? `<button data-runner="${id}">Use ${g.route === "managed" ? "standalone" : "RetroArch"}…</button>` : ""}<button data-go="engines">Engines</button>${g.backup ? `<button data-restore="${id}">Recover previous session…</button>` : ""}<button data-favorite="${id}">${g.favorite ? "★ Unfavorite" : "☆ Favorite"}</button><button data-rename="${id}">Rename</button><button class="danger" data-remove="${id}">Remove from library</button></div>`,
  );
}
async function play(id, cold = false) {
  if (state.active && state.active !== id) {
    toast("Save and close the running game first, then select Play again.");
    return;
  }
  if (state.active === id) {
    toast("This game is already running. Switch to its window.");
    return;
  }
  try {
    await api("play", { id, cold });
  } catch (e) {
    openModal(
      `<h2>Launch help</h2><p>${esc(e.message)}</p><button data-go="engines">Open engines</button>`,
    );
    return;
  }
  closeModal();
  await refresh(true);
  toast("Game launched. Close the emulator to return to the console.");
}
function confirmBox(title, description, button, attr) {
  openModal(
    `<h2>${esc(title)}</h2><p>${esc(description)}</p><button class="danger" ${attr}>${esc(button)}</button>`,
  );
}
function powerMenu() {
  openModal(`<h2>Power</h2>
    <p>Save and exit any running game before leaving or putting this device to sleep.</p>
    <div class="power-actions">
      <button data-quit><strong>Quit OMNIS</strong><span>Return to the desktop</span></button>
      <button data-device-power="sleep"><strong>Sleep</strong><span>Suspend this device</span></button>
      <button data-device-power="shutdown"><strong>Shut down</strong><span>Turn off this device</span></button>
    </div>`);
}

async function fullscreen() {
  const mode = state.window_mode === "console" ? "desktop" : "console";
  await api("window-mode", { mode });
  await refresh();
}

$("#fullscreen").onclick = () => fullscreen().catch((e) => toast(e.message));
document.addEventListener(
  "click",
  action(async (e) => {
    const b = e.target.closest("button");
    if (!b || b.id === "fullscreen" || b.id === "closeModal") return;
    const d = b.dataset;
    if (d.powerMenu !== undefined) powerMenu();
    else if (d.devicePower) {
      const sleep = d.devicePower === "sleep";
      openModal(`<h2>${sleep ? "Put this device to sleep?" : "Shut down this device?"}</h2>
        <p>${sleep ? "OMNIS will be open when the device wakes." : "This shuts down the whole device."}</p>
        <div class="actions"><button data-power-menu>Cancel</button>
        <button class="${sleep ? "primary" : "danger"}" data-confirm-power="${d.devicePower}">${sleep ? "Sleep" : "Shut down"}</button></div>`);
    } else if (d.confirmPower) {
      await api("power", { action: d.confirmPower });
      closeModal();
    } else if (d.view || d.go) go(d.view || d.go);
    else if (d.tv !== undefined) {
      const mode = localStorage.getItem("layout") || "auto";
      localStorage.setItem(
        "layout",
        { auto: "tv", tv: "handheld", handheld: "auto" }[mode],
      );
      syncScreen();
    } else if (d.dsSettings !== undefined) dualScreenSettings();
    else if (d.wiiSettings !== undefined) wiiRemoteSettings();
    else if (d.uninstall !== undefined) {
      openModal(
        `<h2>Uninstall OMNIS?</h2><p>Both options remove the app and its private emulator installs. Games imported from other folders and shared system packages stay where they are.</p><div class="actions"><button class="primary" data-confirm-uninstall="keep">Keep games and saves</button><button class="danger" data-uninstall-all>Remove all OMNIS data…</button></div>`,
      );
    } else if (d.uninstallAll !== undefined) {
      openModal(
        `<h2>Trash OMNIS data?</h2><p>This sends the OMNIS library, saves, emulator profiles and Games/OmniPlay inbox to the trash.</p><button class="danger" data-confirm-uninstall="all">Trash data and uninstall</button>`,
      );
    } else if (d.confirmUninstall) {
      await api("uninstall", { mode: d.confirmUninstall });
      modal.close();
    } else if (d.saveScreens !== undefined || d.saveWii !== undefined) {
      const preferences = { ...state.play_settings };
      if (d.saveScreens !== undefined) {
        if (!$("#ds-ratio").reportValidity() || $("#ds-ratio").value === "")
          return;
        Object.assign(preferences, {
          device: $("#ds-device").value,
          layout: $("#ds-layout").value,
          dock: $("#ds-dock").value,
          tv: $("#ds-tv").value,
          ratio: Number($("#ds-ratio").value),
        });
      } else {
        Object.assign(preferences, {
          remotes: Number($("#wii-remotes").value),
          sensor: $("#wii-sensor").value,
          balance: $("#wii-board").checked,
        });
      }
      await api("play-settings", preferences);
      await refresh();
      closeModal();
      toast("Saved for the next game launch.");
    } else if (d.panel === "display") await api("display", {});
    else if (d.panel === "bluetooth") await pair("");
    else if (d.bt !== undefined)
      await pair(bluetoothList[Number(d.bt)].address);
    else if (d.defaults !== undefined) {
      await api("install", { id: "defaults" });
      await refresh();
    } else if (d.upgrade !== undefined || d.check !== undefined) {
      await api("update", { install: d.upgrade !== undefined });
      await refresh();
    } else if (d.entry !== undefined) {
      const f = listing.items[Number(d.entry)];
      if (f.folder) await browse(pickerMode, f.path);
      else picked(f.path);
    } else if (d.up !== undefined) await browse(pickerMode, listing.parent);
    else if (d.homeDir !== undefined) await browse(pickerMode);
    else if (d.here !== undefined) picked(listing.path);
    else if (d.profile) {
      await api("profile", { value: d.profile });
      await refresh();
      render();
      syncScreen();
    } else if (d.cold)
      confirmBox(
        "Start from boot?",
        "The next clean exit replaces this resume point. In-game saves stay available.",
        "Start from boot",
        `data-boot="${d.cold}"`,
      );
    else if (d.boot) await play(d.boot, true);
    else if (d.restore)
      confirmBox(
        "Recover previous session?",
        "Replace the current resume point with the one from before your last launch. In-game saves may be newer.",
        "Restore",
        `data-recover="${d.restore}"`,
      );
    else if (d.recover) {
      await api("recover", { id: d.recover });
      await refresh(true);
      details(d.recover);
    } else if (d.runner)
      confirmBox(
        "Change emulator?",
        "Each emulator keeps separate saves. Switch back to access the previous set.",
        "Change emulator",
        `data-change="${d.runner}"`,
      );
    else if (d.change) {
      await api("runner", {
        id: d.change,
        runner: game(d.change).route === "managed" ? "standalone" : "managed",
      });
      await refresh(true);
      details(d.change);
    } else if (d.beacon !== undefined) {
      const r = await api("beacon", {});
      await refresh(true);
      details(r.game.id);
    } else if (d.inbox !== undefined) {
      const r = await api("inbox", {});
      await refresh();
      render();
      toast(r.added + " added");
    } else if (d.download !== undefined) {
      await api("download", {
        url: $("#url").value.trim(),
        sha: $("#sha").value.trim(),
      });
      await refresh();
    } else if (d.review !== undefined || d.dismiss !== undefined) {
      const path = state.review[d.review ?? d.dismiss].path;
      await api(d.choice ? "import" : "dismiss", { path, system: d.choice });
      await refresh();
      $("#review").innerHTML = review();
    } else if (d.more !== undefined) {
      const i = limit;
      limit += 60;
      updateResults();
      document.querySelectorAll("#results .tile")[i]?.focus();
    } else if (d.game) details(d.game);
    else if (d.system) {
      filter = d.system;
      query = "";
      favorites = false;
      go("library");
    } else if (d.play) await play(d.play);
    else if (d.pick) await browse(d.pick);
    else if (d.import) {
      const path = $("#path").value.trim(),
        system = $("#system").value;
      if (!path) throw Error("Choose a game file or folder.");
      $("#importResult").textContent = "Checking files…";
      const r = await api(d.import === "file" ? "import" : "scan", {
        path,
        system,
      });
      await refresh();
      if (d.import === "file") {
        toast(r.added ? "Game imported" : "Already in the library");
        go("library");
      } else {
        $("#importResult").textContent =
          `${r.added} games imported.${r.truncated ? " Scan stopped at 10,000 files." : ""}${r.ambiguous.length ? " Check the review queue." : ""}`;
      }
    } else if (d.refreshEngines !== undefined) await refreshEngines();
    else if (d.install) {
      await api("install", { id: d.install });
      await refresh();
    } else if (d.override) overrideBox(d.override);
    else if (d.pickExe !== undefined) await browse("exe");
    else if (d.saveExe) {
      await api("override", { id: d.saveExe, path: $("#exe").value });
      closeModal();
      await refreshEngines();
    } else if (d.favorite) {
      await api("favorite", { id: d.favorite });
      await refresh(true);
      details(d.favorite);
    } else if (d.rename) {
      openModal(
        `<h2>Rename game</h2><div class="field"><input id="newName" maxlength="200" value="${esc(game(d.rename).name)}"></div><button class="primary" data-save-name="${d.rename}">Save</button>`,
      );
    } else if (d.saveName) {
      await api("rename", { id: d.saveName, name: $("#newName").value });
      await refresh(true);
      details(d.saveName);
    } else if (d.remove)
      confirmBox(
        "Remove game?",
        "Only the library entry is removed; your game and saves remain on disk.",
        "Remove",
        `data-confirm-remove="${d.remove}"`,
      );
    else if (d.confirmRemove) {
      await api("remove", { id: d.confirmRemove });
      closeModal();
      await refresh(true);
    } else if (d.stop !== undefined)
      confirmBox(
        "Force stop game?",
        "Save in the emulator first. Force stopping can lose unsaved progress. Normal exit is recommended.",
        "Force stop",
        "data-confirm-stop",
      );
    else if (d.confirmStop !== undefined) {
      await api("stop", {});
      closeModal();
      await refresh(true);
    } else if (d.log) {
      let r = await api("log/" + d.log);
      openModal(`<h2>${esc(d.log)} log</h2><pre>${esc(r.log)}</pre>`);
    } else if (d.quit !== undefined)
      confirmBox(
        "Quit OMNIS?",
        "Close the console application. Games and saves remain on disk.",
        "Quit",
        "data-confirm-quit",
      );
    else if (d.confirmQuit !== undefined) {
      await api("quit", {});
      clearInterval(pollTimer);
      closeModal();
      main.innerHTML =
        '<div class="empty"><h2>OMNIS has stopped.</h2><p>You can close this window and launch OMNIS again whenever you want.</p></div>';
      document
        .querySelectorAll("nav button")
        .forEach((x) => (x.disabled = true));
      $("#running").hidden = true;
    } else if (d.fullscreen !== undefined) await fullscreen();
    else if (d.demo !== undefined) startDemo();
  }),
);
function focusMove(dx, dy) {
  const root = modal.open ? modal : document;
  const items = [
    ...root.querySelectorAll("button:not([disabled]),input,select"),
  ].filter((e) => e.getClientRects().length && e.offsetWidth > 0);
  if (!items.length) return;
  const current = document.activeElement;
  if (!items.includes(current)) {
    items[0].focus();
    return;
  }
  const r = current.getBoundingClientRect(),
    cx = r.x + r.width / 2,
    cy = r.y + r.height / 2;
  let best = null,
    score = Infinity;
  for (const e of items) {
    if (e === current) continue;
    const t = e.getBoundingClientRect(),
      x = t.x + t.width / 2 - cx,
      y = t.y + t.height / 2 - cy,
      along = x * dx + y * dy,
      cross = Math.abs(x * dy - y * dx);
    if (along <= 5) continue;
    const v = along + cross * 3;
    if (v < score) {
      score = v;
      best = e;
    }
  }
  if (best) {
    best.focus({ preventScroll: true });
    best.scrollIntoView({ block: "nearest", inline: "nearest" });
  }
}
function back() {
  if (modal.open) closeModal();
  else if (view !== "home") go("home");
}
let keys = new Set();
document.addEventListener("keydown", (e) => {
  if (e.key === "F11") {
    e.preventDefault();
    if (!e.repeat) fullscreen().catch((error) => toast(error.message));
    return;
  }
  keys.add(e.key);
  if (demo) {
    if (e.key === " " && !e.repeat) demo.paused = !demo.paused;
    if (
      ["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", " "].includes(e.key)
    )
      e.preventDefault();
    return;
  }
  if (e.key === "Escape") {
    e.preventDefault();
    back();
    return;
  }
  if (["INPUT", "SELECT", "TEXTAREA"].includes(e.target.tagName)) return;
  const dirs = {
    ArrowLeft: [-1, 0],
    ArrowRight: [1, 0],
    ArrowUp: [0, -1],
    ArrowDown: [0, 1],
  };
  if (dirs[e.key]) {
    e.preventDefault();
    focusMove(...dirs[e.key]);
  }
});
document.addEventListener("keyup", (e) => keys.delete(e.key));
window.addEventListener("blur", () => keys.clear());
let previous = new Map(),
  lastDir = "",
  lastMove = 0;
const pads = () => Array.from(navigator.getGamepads?.() || []).filter(Boolean);
function controller(t) {
  const list = pads(),
    badge = list.length ? list.length + " connected" : "No pads";
  if ($("#pad").textContent !== badge) $("#pad").textContent = badge;
  if ($("#pads")) {
    let names =
      list.map((p, i) => "P" + (i + 1) + " · " + p.id).join("   /   ") ||
      "Press a controller button to identify it";
    if ($("#pads").textContent !== names) $("#pads").textContent = names;
  }
  let moved = false;
  for (const p of list) {
    const b = (i) => !!p.buttons[i]?.pressed,
      old = previous.get(p.index) || [],
      edge = (i) => b(i) && !old[i];
    previous.set(
      p.index,
      p.buttons.map((q) => q.pressed),
    );
    if (!document.hasFocus() || busy || moved) continue;
    if (edge(1)) {
      back();
      moved = true;
      continue;
    }
    if (demo) {
      if (edge(9)) demo.paused = !demo.paused;
      continue;
    }
    if (!modal.open && (edge(4) || edge(5))) {
      const tabs = [...document.querySelectorAll("nav button")].filter(
        (tab) => tab.getClientRects().length,
      );
      go(
        tabs[
          (tabs.findIndex((e) => e.dataset.view === view) +
            (edge(5) ? 1 : -1) +
            tabs.length) %
            tabs.length
        ].dataset.view,
      );
      moved = true;
      continue;
    }
    const x = b(15)
        ? 1
        : b(14)
          ? -1
          : Math.abs(p.axes[0] || 0) > 0.55
            ? Math.sign(p.axes[0])
            : 0,
      y = b(13)
        ? 1
        : b(12)
          ? -1
          : Math.abs(p.axes[1] || 0) > 0.55
            ? Math.sign(p.axes[1])
            : 0;
    let dir = x ? [x, 0] : [0, y],
      code = dir.join(",");
    if ((x || y) && (code !== lastDir || t - lastMove > 220)) {
      const a = document.activeElement;
      if (a?.tagName === "SELECT" && x) {
        a.selectedIndex =
          (a.selectedIndex + x + a.options.length) % a.options.length;
        a.dispatchEvent(new Event("change"));
      } else focusMove(...dir);
      lastMove = t;
      lastDir = code;
      moved = true;
    }
    if (edge(0)) {
      document.activeElement?.click();
      moved = true;
    }
  }
  if (
    !list.some(
      (p) =>
        [12, 13, 14, 15].some((i) => p.buttons[i]?.pressed) ||
        p.axes.slice(0, 2).some((a) => Math.abs(a) > 0.55),
    )
  )
    lastDir = "";
  requestAnimationFrame(controller);
}
function startDemo() {
  openModal(
    '<h2>Omni Arcade</h2><p class="muted">P1 ↑ ↓ · P2 W S or second pad · Start / Space pauses · B exits.</p><canvas id="arcade" width="560" height="320"></canvas>',
  );
  const c = $("#arcade"),
    ctx = c.getContext("2d");
  let human = false,
    y = 120,
    ai = 120,
    x = 280,
    by = 160,
    vx = 3.5,
    vy = 2.3,
    score = 0,
    other = 0,
    last = 0;
  demo = { frame: 0 };
  function tick(t) {
    if (!demo) return;
    const dt = Math.min(2, (t - last) / 16.67 || 1);
    last = t;
    if (demo.paused || !document.hasFocus()) {
      ctx.fillStyle = "#101014";
      ctx.fillRect(0, 0, 560, 320);
      ctx.fillStyle = "white";
      ctx.font = "26px system-ui";
      ctx.textAlign = "center";
      ctx.fillText("Paused", 280, 160);
      demo.frame = requestAnimationFrame(tick);
      return;
    }
    const [p, p2] = pads();
    let dy = (keys.has("ArrowDown") ? 1 : 0) - (keys.has("ArrowUp") ? 1 : 0);
    if (p) {
      dy += Math.abs(p.axes[1] || 0) > 0.15 ? p.axes[1] : 0;
      dy += (p.buttons[13]?.pressed ? 1 : 0) - (p.buttons[12]?.pressed ? 1 : 0);
    }
    y = Math.max(0, Math.min(250, y + dy * 5 * dt));
    let move = Number(keys.has("s")) - Number(keys.has("w"));
    if (move) human = true;
    if (p2)
      move =
        (p2.buttons[13]?.pressed ? 1 : 0) -
        (p2.buttons[12]?.pressed ? 1 : 0) +
        (Math.abs(p2.axes[1]) > 0.15 ? p2.axes[1] : 0);
    ai = Math.max(
      0,
      Math.min(
        250,
        ai +
          (human || p2
            ? move * 5
            : Math.max(-2.6, Math.min(2.6, (by - ai - 35) * 0.12))) *
            dt,
      ),
    );
    x += vx * dt;
    by += vy * dt;
    if (by < 7 || by > 313) {
      by = Math.max(7, Math.min(313, by));
      vy = -vy;
    }
    if (vx < 0 && x < 28 && x > 10 && by > y - 7 && by < y + 77) {
      x = 28;
      vx = Math.abs(vx) + 0.12;
      vy += (by - y - 35) * 0.04;
    }
    if (vx > 0 && x > 532 && x < 550 && by > ai - 7 && by < ai + 77) {
      x = 532;
      vx = -Math.abs(vx) - 0.12;
      vy += (by - ai - 35) * 0.04;
    }
    if (x < 0 || x > 560) {
      if (x < 0) other++;
      else score++;
      x = 280;
      by = 160;
      vx = x < 0 ? -3.5 : Math.random() > 0.5 ? 3.5 : -3.5;
      vy = 2.3;
    }
    ctx.fillStyle = "#101014";
    ctx.fillRect(0, 0, 560, 320);
    ctx.strokeStyle = "#ffffff33";
    ctx.setLineDash([6, 8]);
    ctx.beginPath();
    ctx.moveTo(280, 0);
    ctx.lineTo(280, 320);
    ctx.stroke();
    ctx.fillStyle = "#fff0d6";
    ctx.fillRect(14, y, 12, 70);
    ctx.fillRect(534, ai, 12, 70);
    ctx.beginPath();
    ctx.arc(x, by, 7, 0, Math.PI * 2);
    ctx.fill();
    ctx.font = "26px system-ui";
    ctx.textAlign = "center";
    ctx.fillText(score + "   :   " + other, 280, 36);
    demo.frame = requestAnimationFrame(tick);
  }
  demo.frame = requestAnimationFrame(tick);
}
(async () => {
  try {
    await refresh();
    syncScreen();
    go("home");
    requestAnimationFrame(controller);
    pollTimer = setInterval(() => {
      if (!busy) poll().catch((e) => toast(e.message));
    }, 850);
  } catch (e) {
    main.textContent = e.message + " Restart OMNIS.";
  }
})();
