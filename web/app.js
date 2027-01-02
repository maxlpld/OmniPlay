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
  if (response.status === 202 && attempt < 60) {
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
          if (target.closest(".rail,dialog"))
            target.style.aspectRatio = String(ratio);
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
const glyphs = {
  plus: "M12 5v14M5 12h14",
  close: "M6 6l12 12M6 18 18 6",
  search: "M17 17l5 5M19 11a8 8 0 1 1-16 0 8 8 0 1 1 16 0",
  gear: "m9 4 1-2h4l1 2 2 1 2-.3 2 3.5-1.6 2v3.6l1.6 2-2 3.5-2-.3-2 1-1 2h-4l-1-2-2-1-2 .3-2-3.5 1.6-2v-3.6L3 8.2l2-3.5L7 5z M15.5 12a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0",
  power: "M12 2v10M6.5 5a9 9 0 1 0 11 0",
  play: "M6 4.5q0-2 1.8-1l13 7.5q1.6 1 0 2l-13 7.5Q6 21.5 6 19.5Z",
  dots: "M5 12h.2M12 12h.2M19 12h.2",
  heart: "M12 21C-8 9 6-2 12 6c6-8 20 3 0 15z",
  arrow: "M5 12h14m-6-6 6 6-6 6",
  left: "M15 5l-7 7 7 7",
  right: "M9 5l7 7-7 7",
  screen: "M3 4h18v13H3zM8 21h8M12 17v4",
  keys: "M2 5h20v14H2zM6 9h.2m3.8 0h.2m3.8 0h.2m3.8 0h.2M6 12h.2m3.8 0h.2m3.8 0h.2m3.8 0h.2M8 15h8",
  pad: "M9 6h6c4-3 6 1 7 10q0 6-6-1H8q-6 7-6 1C3 7 5 3 9 6ZM6 10h4M8 8v4M15 11h.3M18 9h.3",
  chip: "M5 5h14v14H5zM9 9h6v6H9zM9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3",
  pulse: "M2 12h5l3-9 4 18 3-9h5",
  folder: "M2 6q0-2 2-2h6l2 3h8q2 0 2 2v9q0 2-2 2H4q-2 0-2-2Z",
  tune: "M4 6h5m5 0h6M4 18h8m5 0h3M4 12h2m5 0h9M9 4v4h5V4zM6 10v4h5v-4zM12 16v4h5v-4z",
  update:
    "M3 10a9 9 0 0 1 15-5l3 3m0-5v5h-5M21 14a9 9 0 0 1-15 5l-3-3m0 5v-5h5",
  info: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 11v5m0-9v.5",
  exit: "M11 4H4v16h7M9 12h12m-5-5 5 5-5 5",
  clock: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 6v6l4 2",
};
const icon = (name) =>
  `<svg viewBox="0 0 24 24" aria-hidden="true" fill="${name === "play" ? "currentColor" : "none"}" stroke="currentColor" stroke-width="${name === "dots" ? 3.6 : 1.75}" stroke-linecap="round" stroke-linejoin="round"><path d="${glyphs[name]}"/></svg>`;
document
  .querySelectorAll("[data-icon]")
  .forEach((b) => (b.innerHTML = icon(b.dataset.icon)));
function clock() {
  $("#clock").textContent = new Date().toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}
clock();
setInterval(clock, 10000);

// Draw the offline horizon once. The entire scene is a static layer while browsing.
function horizon() {
  const c = $("#horizon"),
    ctx = c.getContext("2d");
  let seed = 8734;
  const rand = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const gradient = (g, ...stops) => {
    stops.forEach(([t, col]) => g.addColorStop(t, col));
    return g;
  };
  ctx.fillStyle = gradient(
    ctx.createLinearGradient(0, 0, 0, 840),
    [0, "#080f2b"],
    [0.35, "#394585"],
    [0.56, "#9f82b9"],
    [0.7, "#ffb0ac"],
    [1, "#303a80"],
  );
  ctx.fillRect(0, 0, 1920, 1000);
  ctx.fillStyle = gradient(
    ctx.createRadialGradient(1430, 410, 80, 1430, 410, 800),
    [0, "#bbecffbb"],
    [0.47, "#635ced55"],
    [1, "#41449d00"],
  );
  ctx.fillRect(0, 0, 1920, 1000);
  for (let i = 0; i < 1900; i++) {
    let x = rand() * 1920,
      y = rand() * 520,
      r = rand() ** 5 * 1.6 + 0.28;
    ctx.fillStyle = "rgba(226,244,255," + rand() * (1 - y / 540) + ")";
    ctx.beginPath();
    ctx.arc(x, y, r, 0, Math.PI * 2);
    ctx.fill();
    if (r > 1.8) {
      ctx.fillRect(x - 5, y - 0.4, 10, 0.8);
      ctx.fillRect(x - 0.4, y - 5, 0.8, 10);
    }
  }
  for (const [x, y, l] of [
    [1210, 216, 240],
    [1610, 272, 95],
    [687, 329, 140],
  ]) {
    ctx.strokeStyle = gradient(
      ctx.createLinearGradient(x, y, x + l, y - l * 0.47),
      [0, "#f1ffff"],
      [1, "#d4e5ff00"],
    );
    ctx.lineWidth = 1.6;
    ctx.beginPath();
    ctx.moveTo(x, y);
    ctx.lineTo(x + l, y - l * 0.47);
    ctx.stroke();
  }
  ctx.shadowColor = "#e0f9ff";
  ctx.shadowBlur = 80;
  ctx.fillStyle = gradient(
    ctx.createLinearGradient(0, 200, 0, 565),
    [0, "#f4fcff"],
    [0.5, "#d1eaff"],
    [1, "#f2c9e411"],
  );
  ctx.beginPath();
  ctx.arc(1420, 390, 164, 0, Math.PI * 2);
  ctx.fill();
  ctx.shadowBlur = 0;
  for (let i = 0; i < 160; i++) {
    let x = rand() * 1920,
      y = 350 + rand() * 245;
    ctx.fillStyle = gradient(
      ctx.createRadialGradient(x, 0, 0, x, 0, 240),
      [0, "#ffecff18"],
      [1, "#ffc9df00"],
    );
    ctx.fillRect(x - 240, y, 480, rand() * 4);
  }
  function ridge(points, color, rough, pines) {
    let out = [];
    const subdivide = (x, y, b, d, a) => {
      if (b - x < 3) {
        out.push([x, y]);
        return;
      }
      let z = (y + d) * 0.5 + (rand() - 0.5) * a;
      subdivide(x, y, (x + b) * 0.5, z, a * 0.62);
      subdivide((x + b) * 0.5, z, b, d, a * 0.62);
    };
    for (let i = 1; i < points.length; i++)
      subdivide(...points[i - 1], ...points[i], rough);
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.moveTo(0, 690);
    for (const [x, y] of out) ctx.lineTo(x, y);
    ctx.lineTo(1920, 690);
    ctx.fill();
    if (pines)
      for (const [x, y] of out) {
        let h = rand() ** 3 * pines + 6;
        for (let j = 0; j < 3; j++) {
          let o = y - h + j * h * 0.23,
            b = o + h * 0.61,
            w = h * (0.08 + j * 0.026);
          ctx.beginPath();
          ctx.moveTo(x, o);
          ctx.lineTo(x - w, b);
          ctx.lineTo(x + w, b);
          ctx.fill();
        }
      }
  }
  ridge(
    [
      [0, 410],
      [600, 490],
      [900, 357],
      [1140, 510],
      [1240, 450],
      [1440, 552],
      [1710, 380],
      [1920, 450],
    ],
    "#7772af",
    103,
    0,
  );
  ridge(
    [
      [0, 470],
      [500, 400],
      [840, 546],
      [1020, 455],
      [1230, 562],
      [1480, 610],
      [1610, 535],
      [1820, 423],
      [1920, 510],
    ],
    "#4b5092",
    80,
    0,
  );
  ridge(
    [
      [0, 455],
      [600, 540],
      [960, 520],
      [1320, 634],
      [1500, 641],
      [1820, 515],
      [1920, 490],
    ],
    "#2e3975",
    40,
    19,
  );
  ridge(
    [
      [0, 480],
      [740, 512],
      [1190, 652],
      [1510, 670],
      [1750, 583],
      [1920, 519],
    ],
    "#161f4c",
    36,
    40,
  );
  ctx.save();
  ctx.translate(0, 1378);
  ctx.scale(1, -1);
  ctx.drawImage(c, 0, 0, 1920, 689, 0, 0, 1920, 689);
  ctx.restore();
  ctx.fillStyle = "#151c4550";
  ctx.fillRect(0, 689, 1920, 400);
  for (let i = 0; i < 3200; i++) {
    let x = rand() * 1920,
      y = 690 + rand() * 270;
    ctx.fillStyle =
      Math.abs(x - 1420) < rand() * 160
        ? "#ffdbff42"
        : rand() < 0.5
          ? "#07143244"
          : "#b3cafa22";
    ctx.fillRect(x, y, rand() * 56, rand() * 2);
  }
  ctx.fillStyle = "#0a112a";
  ctx.beginPath();
  ctx.moveTo(1510, 715);
  ctx.lineTo(1920, 563);
  ctx.lineTo(1920, 1000);
  ctx.lineTo(1510, 1000);
  ctx.fill();
}
horizon();
let pointerSelection = null;
document.addEventListener("pointerdown", (e) => {
  pointerSelection = e.target.closest("[data-feature]") ? selection : null;
});
let selection = "",
  wallId = "",
  wallURL = "",
  section = "general",
  capturing = "",
  pausePage = "",
  pausedId = "";
const pretty = (g) =>
  g.name
    .replace(
      /(\s*\((USA|Europe|Japan|World|Rev [^)]*|En,[-A-Za-z,]+)\))+$/i,
      "",
    )
    .replace(/\s+-\s+/g, " — ");
const elapsed = (g) =>
  g.seconds >= 3600
    ? (g.seconds / 3600).toLocaleString(undefined, {
        maximumFractionDigits: 1,
      }) + " h"
    : g.seconds < 60
      ? "< 1 min"
      : Math.floor(g.seconds / 60) + " min";
function landscape(g) {
  let id = g?.id || "";
  if (wallId === id) return;
  wallId = id;
  const scene = $("#scene");
  scene.replaceChildren();
  if (wallURL) URL.revokeObjectURL(wallURL);
  if (!id) return;
  const fallback = () => {
    if (wallId === id)
      scene.innerHTML = `<div class="wall" data-cover="${esc(id)}"></div>`;
  };
  fetch("/api/banner/" + encodeURIComponent(id), {
    headers: { "X-Omni-Token": token },
  })
    .then((r) => (r.status === 200 ? r.blob() : null))
    .then((blob) => {
      if (wallId !== id) return;
      if (!blob) {
        fallback();
        return;
      }
      const img = new Image();
      img.alt = "";
      img.onerror = fallback;
      img.src = wallURL = URL.createObjectURL(blob);
      scene.append(img);
    })
    .catch(fallback);
}
function feature(g) {
  selection = g?.id || "";
  landscape(g);
  const copy = $(".copy");
  if (!copy) return;
  copy.innerHTML = g
    ? `<div class="kicker">${esc(label(g))}${g.seconds ? `<span>${icon("clock")}${esc(elapsed(g))}</span>` : ""}</div><h1>${esc(pretty(g))}</h1>
   <div class="actions"><button class="launch" data-play="${g.id}" ${catalog(g) ? "disabled" : ""}>${icon("play")}${playLabel(g)}</button>
   <button class="circle" data-game="${g.id}" title="Game options" aria-label="Game options">${icon("dots")}</button></div>`
    : `<div class="kicker">Welcome to OMNIS</div><h1>Add your<br>first game.</h1><div class="actions"><button class="launch" data-pick="file">${icon("plus")}Choose game</button><button data-get-link>Download game</button></div>`;
  document
    .querySelectorAll("[data-feature]")
    .forEach((b) =>
      b.setAttribute("aria-current", String(b.dataset.feature === selection)),
    );
}
function home() {
  const games = [...state.games]
    .sort((a, b) => b.last_played - a.last_played)
    .slice(0, 20);
  main.innerHTML = `<div class="hero"><div class="copy"></div></div><div class="shelf">
    <div class="section"><h2>${games.length ? (games[0].last_played ? "Jump back in" : "Your games") : "Get started"}</h2>${games.length ? `<button class="link" data-go="library">View library ${icon("right")}</button>` : ""}</div>
    <div class="rail">${games.map((g) => `<button class="tile" data-feature="${g.id}" aria-label="${esc(g.name)}">${art(g)}</button>`).join("")}
    ${
      games.length
        ? `<button class="add" data-go="import" aria-label="Import games">${icon("plus")}</button>`
        : `<button data-beacon>${icon("play")}Add Beacon<small>Included GBA game</small></button>
    <button data-panel="bluetooth">${icon("pad")}Pair a controller<small>Bluetooth</small></button><button data-demo>${icon("play")}Try arcade demo<small>No downloads needed</small></button>`
    }</div></div>`;
  feature(games.find((g) => g.id === selection) || games[0]);
  $(".rail").addEventListener(
    "wheel",
    (e) => {
      if (
        Math.abs(e.deltaY) > Math.abs(e.deltaX) &&
        e.currentTarget.scrollWidth > e.currentTarget.clientWidth
      ) {
        e.preventDefault();
        e.currentTarget.scrollLeft += e.deltaY;
      }
    },
    { passive: false },
  );
}
document.addEventListener("focusin", (e) => {
  const id = e.target.dataset.feature;
  if (id && selection !== id) feature(game(id));
});

const portraits = ["ocean", "ember", "forest", "lilac", "ice", "rose"];
const portraitNames = ["Cat", "Fox", "Frog", "Bear", "Penguin", "Rabbit"];
const photos = new Map();
let draftPlayer, pendingPlay;
function portrait(user) {
  if (user.avatar === "photo" && photos.has(user.id))
    return `<img class="portrait" src="${photos.get(user.id)}" alt="">`;
  const i = Math.max(0, portraits.indexOf(user.avatar));
  const ears = [
    '<path d="M16 53 16 17Q18 13 42 32H58Q83 12 84 17L84 53"/>',
    '<path d="M22 60 8 18Q10 10 43 34H57Q90 10 92 18L78 60"/>',
    '<circle cx="29" cy="37" r="16"/><circle cx="71" cy="37" r="16"/>',
    '<circle cx="23" cy="32" r="16"/><circle cx="77" cy="32" r="16"/>',
    '<ellipse cx="50" cy="60" rx="38" ry="43" fill="#192d52"/>',
    '<ellipse cx="34" cy="32" rx="11" ry="29"/><ellipse cx="66" cy="32" rx="11" ry="29"/>',
  ][i];
  return `<svg class="portrait face-${i}" viewBox="0 0 100 100" aria-hidden="true">
  <g fill="${["#263552", "#ffcd8b", "#acffb4", "#ffe0bd", "#f6f9ff", "#fff2fd"][i]}">${ears}
  <ellipse cx="50" cy="102" rx="38" ry="32"/><ellipse cx="50" cy="${i === 5 ? 62 : 56}" rx="${i === 4 ? 30 : 36}" ry="30"/></g>
  <g fill="${i === 0 ? "#fff" : "#182439"}"><ellipse cx="34" cy="54" rx="3.6" ry="5"/><ellipse cx="66" cy="54" rx="3.6" ry="5"/>
  ${i === 4 ? '<path d="M42 61Q50 56 58 61L50 69Z" fill="#ff9875"/>' : '<path d="M46 60Q50 58 54 60L50 65Z"/><path d="M42 66Q46 70 50 65Q54 70 58 66" fill="none" stroke-width="2.3" stroke="' + (i === 0 ? "white" : "#182439") + '" stroke-linecap="round"/>'}</g>
  <g fill="#ff8798" opacity=".58"><ellipse cx="25" cy="62" rx="5" ry="2.7"/><ellipse cx="75" cy="62" rx="5" ry="2.7"/></g></svg>`;
}
async function loadPhotos() {
  for (const u of state.players || []) {
    if (u.avatar !== "photo" || photos.has(u.id)) continue;
    const r = await fetch("/api/avatar/" + u.id, {
      headers: { "X-Omni-Token": token },
    });
    if (r.ok) photos.set(u.id, URL.createObjectURL(await r.blob()));
  }
  const user = state.players?.find((u) => u.id === state.player);
  if (user) {
    $("#who").innerHTML = portrait(user);
    $("#who").title = user.name + " · Players";
  }
}
function playerCards(launch = false) {
  return `<div class="player-list">${(state.players || []).map((u) => `<button class="player-card" ${launch ? "data-as" : "data-edit-player"}="${u.id}">${portrait(u)}<strong>${esc(u.name)}</strong></button>`).join("")}
  ${state.players?.length < 12 ? `<button class="player-card" data-add-player><span class="portrait new-player">${icon("plus")}</span><strong>Add player</strong></button>` : ""}</div>`;
}
function choosePlayer(id, cold) {
  pendingPlay = { id, cold };
  const g = game(id);
  openModal(`<section class="chooser"><p class="eyebrow">${esc(pretty(g))}</p><h2>Who’s playing?</h2>${playerCards(true)}
  <p class="muted">${g.system === "steam" ? "Steam uses the active Steam account for saves." : cold ? "Start from boot for the selected player." : "Each player has their own saves."}</p></section>`);
  modal.querySelector('[data-as="' + state.player + '"]')?.focus();
}
function playerEditor(id, keep = false) {
  if (!keep)
    draftPlayer = {
      ...((state.players || []).find((u) => u.id === id) || {
        name: "",
        avatar: portraits[(state.players?.length || 0) % 6],
      }),
    };
  const u = draftPlayer;
  openModal(`<h2>${u.id ? "Edit player" : "New player"}</h2><div class="identity">${portrait(u)}<label>Player name<input id="player-name" maxlength="24" autocomplete="off" placeholder="Your name" value="${esc(u.name)}"></label></div>
  <div class="avatar-list">${portraits.map((avatar, i) => `<button aria-label="${portraitNames[i]}" aria-pressed="${u.avatar === avatar}" data-avatar="${avatar}">${portrait({ avatar })}</button>`).join("")}</div>
  <button data-picture>${icon("folder")}${u.picture ? esc(u.picture.split("/").pop()) : "Choose a photo"}</button>
  <p class="muted">PNG, JPEG or WebP up to 5 MiB</p>
  <div class="actions"><button class="primary" data-save-player>${u.id ? "Save changes" : "Create player"}</button>
  ${u.id && u.id !== state.player ? `<button data-select-player="${u.id}">Switch to ${esc(u.name)}</button>` : ""}</div>`);
  $("#player-name").focus();
}
function bytes(n) {
  if (n == null) return "Unavailable";
  const i = Math.max(0, Math.min(4, Math.floor(Math.log2(n || 1) / 10)));
  return (
    (n / 1024 ** i).toLocaleString(undefined, { maximumFractionDigits: 1 }) +
    " " +
    ["B", "KiB", "MiB", "GiB", "TiB"][i]
  );
}
async function storagePage() {
  const target = $("#storage-info"),
    s = await api("storage");
  if (!target?.isConnected) return;
  const entries = [
    ...s.rows,
    ...state.games.filter((g) => g.system === "steam" && g.installed),
  ]
    .filter((x) => game(x.id))
    .sort((a, b) => b.size - a.size);
  target.innerHTML = `<div class="panel capacity"><small>OMNIS drive</small><h3>${bytes(s.free)} free <span>of ${bytes(s.total)}</span></h3>
  <progress max="${s.total}" value="${s.total - s.free}"></progress><small>${s.retained.length ? s.retained.length + " removed · " : ""}Sizes include games on other drives.</small></div>
  <div class="section"><h3>Games by size</h3><button data-reload-storage>Refresh</button></div>
  ${
    entries
      .map((x) => {
        const g = game(x.id);
        return `<button class="disk-game" data-manage="${g.id}">${art(g)}<span><strong>${esc(pretty(g))}</strong><small>${esc(label(g))} · ${g.system === "steam" ? "Managed by Steam" : g.source ? "OMNIS copy" : "Linked file"}${x.saves ? " · " + bytes(x.saves) + " save data" : ""}</small></span><b>${bytes(x.size)}</b>${icon("right")}</button>`;
      })
      .join("") || "<p>No games installed yet.</p>"
  }
  ${s.retained.length ? `<div class="section"><h3>Kept saves</h3></div><p class="muted">Reimport the same game file to reconnect these saves.</p>${s.retained.map((x) => `<button class="disk-game" data-forget="${esc(x.token)}"><span>${esc(x.name)}</span><b>${bytes(x.size)}</b>${icon("right")}</button>`).join("")}` : ""}`;
}
function manageGame(id) {
  const g = game(id);
  const steam = g.system === "steam";
  openModal(`<p class="eyebrow">${esc(label(g))} · ${bytes(g.size)}</p><h2>${esc(pretty(g))}</h2>
 <p>${steam ? "Steam manages installation and saves. Confirm removal in Steam." : g.source ? "Remove the stored game for all players. The original download stays untouched. Reimport the identical file to recover retained progress." : "This file lives outside OMNIS. Removing its listing keeps the original and saves, and frees no disk space."}</p>
 ${g.legacy ? "<p>Older shared emulator data will stay on disk.</p>" : ""}
 <div class="actions"><button data-cancel-storage>Cancel</button>${steam ? `<button data-steam-remove="${id}">Uninstall in Steam</button>` : g.source ? `<button data-delete-kind="keep" data-id="${id}">Remove game · keep saves</button><button class="danger" data-delete-kind="all" data-id="${id}">Remove game and all players’ saves</button>` : `<button data-confirm-remove="${id}" data-mode="unlink">Remove listing</button>`}</div>`);
}
function steamSettings() {
  const count = state.games.filter((g) => g.system === "steam").length;
  return `<div class="panel"><h3>${state.steam ? esc(state.steam.name) : "Connect Steam"}</h3>
 <p>${state.steam ? count + " games in your shared library. Refresh after changing installations." : "Sign in to the Steam app on this device. Connect to show installed titles from its library folders."}</p>
 <div class="actions"><button class="primary" data-sync-steam>${state.steam ? "Refresh Steam" : "Connect Steam"}</button>${state.steam_linked ? "<button data-unlink-steam>Disconnect</button>" : ""}</div>
 <p class="muted">Steam opens its own games and controls saves, purchases and cloud sync. OMNIS profiles do not switch Steam accounts. Steam titles run outside the OMNIS emulator sandbox.</p></div>
 ${state.steam ? `<div class="panel"><h3>Include uninstalled games</h3><p>Optional · Enter your Steam Web API key for one sync. OMNIS sends it only to Steam and saves the game list locally. Never enter a password.</p><input id="steam-key" type="password" maxlength="32" autocomplete="off" placeholder="Steam Web API key"><button data-owned-steam>Sync owned games</button></div>` : ""}`;
}

const categories = [
  ["people", "pad", "Players"],
  ["storage", "folder", "Storage"],
  ["steam", "play", "Steam"],
  ["general", "screen", "Display"],
  ["playback", "pulse", "Gameplay"],
  ["keys", "keys", "Keyboard"],
  ["devices", "pad", "Controllers"],
  ["screens", "tune", "DS & 3DS"],
  ["privacy", "info", "Security & Brave"],
  ["engines", "chip", "Engines"],
  ["updates", "update", "Updates"],
  ["system", "info", "System"],
];
function settings() {
  main.innerHTML = `<div class="settings"><aside><h1>Settings</h1>${categories.map(([id, i, title]) => `<button data-section="${id}" class="${section === id ? "active" : ""}">${icon(i)}${title}</button>`).join("")}</aside><article id="setting"></article></div>`;
  settingsBody();
}
function settingsBody() {
  let target = $("#setting");
  if (!target) return;
  const title = categories.find((c) => c[0] === section)[2];
  const pages = {
    people: `<p class="muted">One shared library. Choose a player before launch when there’s more than one. Your original saves belong to the first player.</p>${playerCards()}<p>Active player · ${esc(state.players?.find((u) => u.id === state.player)?.name)}</p>`,
    storage: '<div id="storage-info">Checking storage…</div>',
    steam: steamSettings(),
    privacy: `<div class="panel"><h3>Private Brave</h3><p>Browse HTTPS sites in a temporary profile. Your usual cookies, files and clipboard stay outside. Websites can still see your public IP. Avoid signing in.</p><button class="primary" data-brave>Open private Brave</button><p class="muted">Wait for a download to finish, then choose Finish &amp; check. Select one game or archive to import. Closing discards temporary downloads.</p></div><div class="panel"><h3>Download protection</h3><p>ClamAV checks signatures, YARA looks for suspicious patterns and file checks look for disguised applications. Archives get a second check after extraction.</p><p>Browser and direct downloads require every check to pass. Large games are scanned in overlapping sections. This can miss whole-file patterns. No scanner can guarantee safety.</p><p>Games are scanned on import. Unchanged games skip repeat scans. Use Library → game → Check files to scan again.</p></div>`,
    general: `<div class="panel"><div class="row"><div><strong>Window mode</strong><small>F11 to switch at any time</small></div><button data-fullscreen>${state.window_mode === "console" ? "Switch to desktop" : "Switch to console"}</button></div><div class="row"><strong>Interface size</strong><button data-tv>Automatic</button></div><div class="row"><strong>Display</strong><button data-panel="display">Move to next display</button></div></div><div class="panel"><h3>Picture</h3>${profileButtons()}</div><button data-demo>${icon("play")}Play arcade demo</button>`,
    devices: `<div class="panel"><h3>Connected controllers</h3><p id="pads"></p><button data-panel="bluetooth">Pair controllers</button></div><div class="panel"><h3>Wii</h3><button data-wii-settings>Wii Remotes & accessories ${icon("right")}</button></div>`,
    screens: `<div class="panel"><h3>Dual screens</h3><p>Choose your device, screen layout and TV connection.</p><button data-ds-settings>DS & 3DS screens ${icon("right")}</button></div>`,
    updates: '<div class="panel" id="updates"></div>',
    system: `<div class="panel"><h3>OMNIS ${esc(state.version)}</h3><div class="actions"><button data-log="game">Last game log</button><button data-log="install">Installation log</button></div></div><div class="panel"><h3>Desktop shortcuts</h3><div class="actions"><button data-hide="yes">Hide legacy emulators</button><button data-hide="no">Restore shortcuts</button></div></div><div class="actions"><button data-power-menu>Power</button><button data-uninstall class="danger">Uninstall OMNIS…</button></div>`,
    engines: `<div class="actions"><button data-setup="">Console files</button><button data-defaults>Set up engines</button><button data-refresh-engines>Refresh</button><button data-log="install">Installation log</button></div><p id="installStatus"></p><div id="engineRows">${engineRows()}</div>`,
  };
  target.innerHTML =
    `<h2>${title}</h2>` +
    (section === "keys"
      ? keyboard()
      : section === "playback"
        ? playback()
        : pages[section]);
  if (section === "storage") storagePage().catch((e) => toast(e.message));
  if (section === "engines") refreshEngines().catch((e) => toast(e.message));
  updateInstall();
  syncScreen();
}
const profileButtons = () =>
  `<div class="segments">${["sharp", "pixel", "soft"].map((p, i) => `<button data-profile="${p}" aria-pressed="${state.profile === p}">${["Sharp", "Integer", "Smooth"][i]}</button>`).join("")}</div>`;
function playback() {
  const p = state.playback || {};
  return `<div class="panel">${!pausedId ? `<label class="row"><strong>Play inside OMNIS</strong><input type="checkbox" data-pref="embedded" ${p.embedded ? "checked" : ""}></label><p>Supported cores and compatible X11 game windows play here. Standalone emulators use their own controls. Turn this off for a separate window.</p>` : ""}
 <label class="row"><span>Volume</span><input aria-label="Volume" type="range" min="0" max="100" step="5" data-pref="volume" value="${p.volume}"><output>${p.volume}%</output></label>
 ${pref("hud", "Performance", [
   ["off", "Off"],
   ["tl", "Top left"],
   ["tr", "Top right"],
   ["bl", "Bottom left"],
   ["br", "Bottom right"],
 ])}
 ${pref("stats", "Show", [
   ["fps", "FPS"],
   ["full", "FPS + frame time"],
 ])}</div>
 <div class="panel"><h3>Next launch</h3>${pref(
   "buffer",
   "Audio buffer",
   [48, 64, 80, 96, 128].map((x) => [x, x + " ms"]),
 )}
 ${pref("cpu", "DS processor", [
   ["jit", "Fast · JIT"],
   ["interpreter", "Compatibility"],
 ])}
 <p>Try 96 or 128 ms if you hear crackling. Choose a lower buffer if the sound is late.</p></div>`;
}
const pref = (key, title, opts) =>
  preferenceSelect("opt-" + key, title, opts, state.playback?.[key]).replace(
    "<select ",
    "<select data-pref='" + key + "' ",
  );
const keyLabels = {
  up: "Up",
  down: "Down",
  left: "Left",
  right: "Right",
  select: "Select",
  start: "Start",
  pen_up: "Stylus up",
  pen_down: "Stylus down",
  pen_left: "Stylus left",
  pen_right: "Stylus right",
  r2: "R2 / Tap",
};
function keyboard() {
  const m = state.playback?.keys || {};
  return `<p>Choose a control and press a key. Shared keys swap places. Esc cancels.</p>
  <div class="actions">${["QWERTY", "AZERTY", "QWERTZ"].map((name) => `<button data-preset="${name}">${name}</button>`).join("")}</div>
  <div class="keymap">${Object.entries(m)
    .map(
      ([id, k]) =>
        `<button data-bind="${id}"><span>${keyLabels[id] || id.toUpperCase()}</span><kbd>${esc(k)}</kbd></button>`,
    )
    .join("")}</div>
  <p>In-window games only. Esc or F1 opens the pause menu. F11 switches window mode.</p>`;
}
function updatePanel() {
  capturing = "";
  if (pausedId) quick(pausePage);
  else if (view === "settings") settingsBody();
}
async function savePref(changes) {
  const next = { ...state.playback, ...changes };
  await api("playback", next);
  state.playback = next;
}
document.addEventListener("input", (e) => {
  if (e.target.dataset.pref === "volume")
    e.target.nextElementSibling.textContent = e.target.value + "%";
});
document.addEventListener("change", async (e) => {
  const el = e.target,
    k = el.dataset.pref;
  if (!k) return;
  try {
    await savePref({
      [k]:
        el.type === "checkbox"
          ? el.checked
          : ["buffer", "volume"].includes(k)
            ? Number(el.value)
            : el.value,
    });
  } catch (err) {
    toast(err.message);
    updatePanel();
  }
});
async function bindKey(e) {
  const id = capturing;
  capturing = "";
  const key =
    { " ": "SPACE", CONTROL: "CTRL" }[e.key.toUpperCase()] ||
    e.key.toUpperCase().replace(/^ARROW/, "");
  if (key !== "ESCAPE") {
    const keys = { ...state.playback.keys },
      other = Object.keys(keys).find((k) => keys[k] === key);
    if (other) keys[other] = keys[id];
    keys[id] = key;
    try {
      await savePref({ keys });
    } catch (err) {
      toast("That key is reserved or unsupported. Choose another.");
    }
  }
  updatePanel();
  document.querySelector(`[data-bind="${id}"]`)?.focus();
}
window.showPause = async (id, image) => {
  if (!id) return;
  closeModal();
  pausedId = id;
  $("#frozen").src = image;
  $("#pause").hidden = false;
  document.body.classList.add("paused");
  for (const el of document.querySelectorAll(
    "main,header,footer,#tasks,#running",
  ))
    el.inert = true;
  quick("");
  if (state.active !== id) await refresh();
};
function hidePause() {
  hideMenuPointer();
  pausedId = "";
  pausePage = "";
  capturing = "";
  $("#pause").hidden = true;
  $("#frozen").removeAttribute("src");
  $("#quick").replaceChildren();
  document.body.classList.remove("paused");
  for (const el of document.querySelectorAll(
    "main,header,footer,#tasks,#running",
  ))
    el.inert = false;
}
function quick(tab) {
  pausePage = tab;
  capturing = "";
  const g = game(pausedId),
    title = {
      keys: "Keyboard",
      playback: "Gameplay",
      picture: "Picture",
      exit: "Save and exit",
      layout: "DS screens",
    }[tab];
  const body =
    tab === "keys"
      ? keyboard()
      : tab === "playback"
        ? playback()
        : tab === "picture"
          ? profileButtons()
          : tab === "layout"
            ? `<div class="panel">${preferenceSelect(
                "live-layout",
                "Layout",
                [
                  ["auto", "Automatic"],
                  ["top", "Larger top"],
                  ["equal", "Equal"],
                  ["stacked", "Stacked"],
                  ["bottom", "Larger touch"],
                ],
                state.play_settings.layout,
              )}${preferenceSelect(
                "live-ratio",
                "Size ratio",
                [1, 1.25, 1.5, 1.75, 2, 2.5, 3, 4].map((v) => [v, v + "×"]),
                state.play_settings.ratio,
              )}</div><button data-apply-layout>Apply</button>`
            : tab === "exit"
              ? `<p>OMNIS will request a resume point and return to your library. Keep an in-game save for cores without save states.</p><button data-quick="">Cancel</button><button data-session="exit">Save and exit</button>`
              : `<button class="launch" data-session="resume">${icon("play")}Resume</button>
 <button data-quick="playback">${icon("pulse")}Audio & performance ${icon("right")}</button>
 <button data-quick="picture">${icon("screen")}Picture ${icon("right")}</button>
 ${g?.system === "nds" ? `<button data-quick="layout">${icon("tune")}DS screens ${icon("right")}</button>` : ""}
 <button data-quick="keys">${icon("keys")}Keyboard ${icon("right")}</button>
 <button data-quick="exit">${icon("exit")}Save and exit ${icon("right")}</button>`;
  $("#quick").innerHTML = tab
    ? `<button class="link" data-quick="">${icon("left")}Pause menu</button><h2>${title}</h2>${body}`
    : `<span class="kicker">Paused</span><h2>${g ? esc(pretty(g)) : "Game"}</h2>${body}`;
  $("#quick").scrollTop = 0;
  $("#quick button")?.focus({ preventScroll: true });
}
async function session(action) {
  const id = pausedId;
  if (!id) return;
  await api("session", { id, action });
  hidePause();
}

const catalog = (g) =>
  ["ps5", "xone", "series", "vita"].includes(g.system) ||
  (g.system === "switch2" && !/\.nup$/i.test(g.path)) ||
  /\.pkg$/i.test(g.path);
const playLabel = (g) =>
  g.system === "steam"
    ? g.installed
      ? "Play in Steam"
      : "Install in Steam"
    : catalog(g)
      ? "Catalog only"
      : g.resume
        ? "Resume"
        : "Play";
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
const art = (g) =>
  `<div data-cover="${esc(g.id)}" class="art"><span>${esc(g.system.toUpperCase())}</span><strong>${esc(pretty(g))}</strong></div>`;
const tile = (g) =>
  `<button class="tile" data-game="${g.id}">${art(g)}<div class="title">${g.favorite ? icon("heart") : ""}${esc(pretty(g))}</div><div class="sub">${esc(label(g))} · ${g.system === "steam" && !g.installed ? "Not installed" : bytes(g.size)}</div></button>`;
const grid = (gs) =>
  gs.length
    ? `<div class="grid">${gs.map(tile).join("")}</div>`
    : `<div class="empty"><h2>No games here yet</h2><p>Import your own game files to start building your console.</p><button class="primary" data-go="import">Import games</button></div>`;
const head = (a, b) =>
  `<div class="pagehead"><h1>${esc(a)}</h1><p class="muted">${esc(b)}</p></div>`;
const options = () =>
  `<option value="auto">Automatic detection</option>${Object.entries(
    state.systems,
  )
    .filter(([k]) => k !== "steam")
    .map(([k, v]) => `<option value="${k}">${esc(v)}</option>`)
    .join("")}`;
function openModal(html) {
  if ($("#toast")) {
    document.body.append($("#toast"));
    $("#toast").hidden = true;
  }
  $("#modalBody").innerHTML = html;
  modal.classList.toggle("choose-player", !!$(".chooser"));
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
  document.body.dataset.page = view;
  if (view === "home") {
    home();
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
        )}</select><button id="favFilter" aria-pressed="${favorites}">${favorites ? "Favorites" : "Favorites"}</button><button data-go="systems">Consoles</button><button data-go="import">Import games</button></div><div id="results"></div>`;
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
      head(
        "Import",
        "Choose a file or paste a link. OMNIS checks it and selects the emulator.",
      ) + `<div class="import-grid">
      <section class="panel"><h2>On this device</h2>
      <p class="muted">Choose a game or an archive containing one game. For Switch 2, choose a complete .nup file. Originals stay on your device.</p>
      <div class="actions"><button class="primary" data-pick="file">${icon("plus")}Choose game</button>
      <button data-pick="folder">Add folder</button><button data-setup="">Console files</button></div>
      <p id="importResult" role="status"></p>
      <details><summary>More options</summary>
      <div class="field"><label for="system">Console</label><select id="system">${options()}</select>
      <label for="path">File or folder path</label><input id="path" placeholder="/home/you/Games/example.gba">
      <label><input type="checkbox" id="ask-original"> Offer to delete the original after copying</label>
      <div class="actions"><button data-import="file">Import file</button><button data-import="folder">Scan folder</button></div>
      <small>${esc(state.inbox)}</small><button data-inbox>Scan inbox</button></div></details>
      <button data-beacon>Add Beacon · included game</button></section>
      <section class="panel browser-shortcuts"><h2>Download a game</h2>
      <p class="muted">Open a saved website or any HTTPS address in private Brave. Only download files you have permission to use.</p>
      <div class="files" aria-label="Saved websites">
      <button data-brave="https://r-roms.github.io/">r-ROMs</button>
      <button data-brave="https://www.reddit.com/r/Piracy/wiki/megathread/emulators/">Reddit · Emulators</button>
      <button data-brave="https://www.axekin.com/">Axekin</button></div>
      <div class="inputrow actions"><input aria-label="Website address" id="website-url" placeholder="https://example.org">
      <button class="primary" data-brave-address>Open page</button><button data-brave>Search the web</button></div>
      <small class="muted">Shortcuts are not safety endorsements. Finish &amp; check scans completed downloads before import.</small>
      <details class="direct-download"><summary>Direct game download link</summary>
      <div class="field"><input aria-label="Game download link" type="url" id="url" placeholder="https://example.org/game.gba">
      <details><summary>Verify a checksum</summary><input aria-label="SHA-256" id="sha" placeholder="Optional SHA-256"></details>
      <button class="primary" data-download>Download and check</button></div></details><p id="job">${esc(state.job?.message)}</p></section>
      <div class="panel" id="review">${review()}</div></div>`;
  } else if (view === "settings") settings();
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
    <label class="play-field" for="ds-ratio"><span>Screen size ratio</span><input id="ds-ratio" type="number" min="1" max="4" step="0.25" value="${esc(settings.ratio)}"></label>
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

let pointerTimer;
function hideMenuPointer() {
  clearTimeout(pointerTimer);
  document.body.classList.remove("mouse-visible");
}
document.addEventListener("pointermove", (event) => {
  if (event.pointerType !== "mouse" || !document.body.classList.contains("console-mode")) return;
  if ((state.active && !pausedId) || demo) return hideMenuPointer();
  document.body.classList.add("mouse-visible");
  clearTimeout(pointerTimer);
  pointerTimer = setTimeout(hideMenuPointer, 2000);
}, { passive: true });
window.addEventListener("blur", hideMenuPointer);
document.addEventListener("keydown", hideMenuPointer, true);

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
  if (!lounge || (state.active && !pausedId)) hideMenuPointer();
  $('nav [data-view="home"]').textContent = lounge ? "Play" : "Home";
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
    }</p><p>For in-window games, use Esc or Start + Select to pause.</p><h2>Standalone emulators</h2>` +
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
  if ($("#engineRows")) $("#engineRows").innerHTML = engineRows();
}
function go(v) {
  if (v === "settings" && view !== "settings") section = "general";
  closeModal();
  if (v === "engines") {
    section = "engines";
    v = "settings";
  }
  view = v;
  render();
  syncScreen();
  updateInstall();

  main.scrollTop = 0;
  capturing = "";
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
let artworkId,
  pickerMode,
  listing,
  bluetoothList = [];
let setupSystem, setupSlot, setupRetry, setupFolder = "";
const supportedSetup = ["ps1", "ps2", "ps3", "xbox", "switch"];
async function consoleFiles(system = "", retry = null, notice = "") {
  const consoles = await api("system-files");
  setupSystem = system;
  setupRetry = retry;
  const missing = (c) => c.files.filter(f => !f.optional && !f.present).length;
  if (!system) {
    openModal(`<h2>Console files</h2>
      <p>Choose your console. Import once for all players and games. OMNIS scans each file and sets up the emulator when you play.</p>
      <div class="files">${Object.entries(consoles).map(([id, c]) =>
        `<button data-setup="${id}">${esc(c.name)} · ${missing(c) ? missing(c) + " to import" : id === "ps1" && !c.files[0].present ? "OpenBIOS included" : "Files imported"}</button>`).join("")}</div>
      <p class="muted">Other systems have no guided file import. Custom emulators manage their own setup.</p>`);
    return;
  }
  const c = consoles[system];
  const note = {
    ps1: "DuckStation includes OpenBIOS. A personal BIOS is optional.",
    ps2: "Choose your BIOS. OMNIS selects it in PCSX2. Existing local BIOS files are also checked when you play.",
    ps3: "Select the update file from PlayStation. RPCS3 installs it on first play in each game profile.",
    xbox: "Choose all three files. Each game profile gets a private disk. Replacing the template keeps existing disks and saves.",
    switch: "Choose your exported files. Leave the firmware zipped. OMNIS sets up Eden locally.",
  };
  openModal(`<div class="eyebrow">Console files</div><h2>${esc(c.name)}</h2>
    <p>${note[system]}</p>
    ${notice ? `<p role="status">${esc(notice)}</p>` : ""}
    <div class="files">${c.files.map(f =>
      `<button data-slot="${esc(f.slot)}" class="${!f.optional && !f.present ? "primary" : ""}">${esc(f.label)} · ${f.present ? "Imported · Replace" : "Choose file"}</button>`).join("")}</div>
    <div class="actions"><button data-setup="">All consoles</button><button data-setup-done>Done</button></div>`);
  ($("#modalBody [data-slot].primary") || $("#modalBody [data-slot]"))?.focus();
}
async function saveConsoleFile(path) {
  const system = setupSystem, retry = setupRetry;
  setupFolder = listing.path;
  openModal('<h2>Checking console file</h2><progress></progress><p id="file-step" role="status">Preparing import…</p>');
  try {
    const {id} = await api("system-file", {system, slot: setupSlot, path});
    while ($("#file-step") && modal.open) {
      const {job} = await api("status");
      const line = $("#file-step");
      if (!line || !modal.open) return;
      if (job.id !== id) throw Error("Check the console file list.");
      if (!job.running) {
        if (!job.imported) throw Error(job.message);
        const info = (await api("system-files"))[system];
        if (retry && info.files.every(f => f.present || f.optional) && modal.open)
          return play(...retry);
        return consoleFiles(system, retry, job.message);
      }
      line.textContent = job.message;
      await new Promise(resolve => setTimeout(resolve, 600));
    }
  } catch (e) {
    if (modal.open) await consoleFiles(system, retry, e.message);
  }
}

async function browse(mode, path = "") {
  pickerMode = mode;
  listing = await api("browse", {
    path,
    slot: mode === "console" ? setupSlot : undefined,
    exe: mode === "exe",
    art: mode === "art" || mode === "photo",
  });
  openModal(
    `${mode === "console" ? '<button data-setup-back>Back to console files</button>' : ""}<h2>${mode === "console" ? "Choose " + esc(setupSlot) : mode === "folder" ? "Choose folder" : "Choose file"}</h2><p>${esc(listing.path)}</p><div class="actions"><button data-up>↑ Parent</button><button data-home-dir>Home</button>${mode === "folder" ? '<button class="primary" data-here>Use this folder</button>' : ""}</div><div class="files">${listing.items.map((f, i) => (f.folder || mode !== "folder" ? `<button data-entry="${i}">${f.folder ? "▸ " : ""}${esc(f.name)}</button>` : "")).join("")}</div>`,
  );
}
async function picked(path) {
  if (pickerMode === "console") return saveConsoleFile(path);
  if (pickerMode === "photo") {
    draftPlayer.picture = path;
    playerEditor(null, true);
  } else if (pickerMode === "art") {
    await api("set-cover", { id: artworkId, path });
    const previous = covers.get(artworkId);
    covers.delete(artworkId);
    previous?.then((src) => {
      if (src) URL.revokeObjectURL(src);
    });
    closeModal();
    wallId = "";
    render();
    details(artworkId);
  } else if (pickerMode === "exe") {
    dismissPicker();
    $("#exe").value = path;
  } else {
    closeModal();
    await beginImport(pickerMode === "folder" ? "scan" : "import", {
      path, system: $("#system")?.value || "auto",
      ask_original: !!$("#ask-original")?.checked,
    });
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
  const runningKey = g
    ? g.id + (state.play_hint || "") + state.integrated + state.closing
    : "";
  if (el.dataset.active === runningKey) return;
  el.dataset.active = runningKey;
  el.hidden = !g;
  el.innerHTML =
    state.integrated && g
      ? `<span>${state.closing ? "Saving" : "Starting"} ${esc(pretty(g))}…</span><button data-stop>Force stop…</button>`
      : g
        ? `<span><span class="ready">●</span> Running: <strong>${esc(g.name)}</strong> · ${state.managed ? "Start + Select for menu · Quit RetroArch to save" : "Save and exit the emulator to switch games."} ${esc(state.play_hint || "")}</span><button class="danger" data-stop>Force stop…</button>`
        : "";
}
async function refresh(renderPage = false) {
  const prev = state.active,
    old = state.install;
  state = await api("state");
  await loadPhotos();
  importStatus(state.job);
  if (pausedId && !state.active) hidePause();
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
    $("#engineRows")
  )
    await refreshEngines();
}
async function poll() {
  if (busy) return;
  const info = await api("status");
  if (busy) return;
  state.closing = info.closing;
  state.hosted = info.hosted;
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
  } else importStatus(info.job);
}
function isInside(g) {
  return (
    g.route === "managed" &&
    state.playback?.embedded &&
    state.integrated_cores?.includes(
      state.cores?.[g.system]?.replace("_libretro", ""),
    )
  );
}
function storageInfo(g) {
  const path =
    `<p class="muted">${esc(g.path)}</p>` +
    (g.scan_warnings || [])
      .map((x) => `<p>Import warning · ${esc(x)}</p>`)
      .join("");
  if (g.missing_copy)
    return `<strong>Stored file missing · keep the original</strong>${path}`;
  if (g.source) return `<strong>Stored in OMNIS</strong>${path}`;
  const action = g.copyable
    ? `<button data-store="${g.id}">Copy to OMNIS</button>`
    : "<p>Keep this game and its companion files together.</p>";
  return `<strong>Linked · keep the original file</strong>${path}${action}`;
}
let question = null,
  lastImport = "",
  progressJob = "";
async function beginImport(kind, data = {}) {
  const { id } = await api(kind, data);
  await watchImport(id);
}
async function watchImport(id) {
  progressJob = id;
  openModal(
    '<div class="eyebrow">Import</div><h2>Checking files</h2><p id="fileName"></p><progress></progress><p id="copyStatus">Preparing…</p>',
  );
  await refresh();
}
async function answerImport(action) {
  if (!question) return;
  const token = question.token;
  question = null;
  closeModal();
  await api("decision", { token, action });
  await refresh();
}
modal.addEventListener("close", () => {
  if (!modal.open && question)
    answerImport(question.actions[0]).catch((e) => toast(e.message));
});
function importStatus(job) {
  if (!job?.id || job.kind === "system-file") return;
  if ($("#job")) $("#job").textContent = job.message;
  const q = job.prompt;
  if (question && q?.token !== question.token) {
    question = null;
    closeModal();
  }
  if (job.running) {
    if ($("#copyStatus")) {
      $("#copyStatus").textContent = job.message;
      $("#fileName").textContent = job.file || "";
    }
    if (!q || question || (modal.open && !$("#copyStatus"))) return;
    question = q;
    const titles = {
      stored: "Game saved",
      erase: "Delete the original?",
      system: "Choose a console",
      download: "Check a download",
    };
    const labels = {
      skip: "Skip import",
      keep: "Keep original",
      delete: "Delete original…",
      erase: "Delete permanently",
    };
    openModal(`<div class="eyebrow">Import · OMNIS</div><h2>${titles[q.kind]}</h2>
      <p><bdi>${esc(q.path)}</bdi></p>
      <p>${esc(q.message)}</p>
      <div class="actions">${q.actions.map((a, i) => `<button class="${i === 0 ? "primary" : ["delete", "erase"].includes(a) ? "danger" : ""}" data-decision="${esc(a)}">${esc(labels[a] || state.systems[a] || a)}</button>`).join("")}</div>`);
    $("#modalBody button").focus();
    return;
  }
  if (lastImport === job.id) return;
  lastImport = job.id;
  if (progressJob === job.id) {
    progressJob = "";
    if ($("#copyStatus")) closeModal();
    if (job.game && ["import", "brave", "download"].includes(job.kind)) {
      selection = job.game;
      go("home");
      const g = game(job.game);
      if (g) {
        openModal(`<div class="eyebrow">${esc(label(g))}</div><h2>${esc(pretty(g))}</h2>
          <p>${esc(job.message)}</p><div class="actions">
          ${catalog(g) ? "<p>Library entry only. Playback is unavailable.</p>" : `<button class="primary" data-play="${g.id}">${playLabel(g)}</button>`}
          <button data-go="import">Add another</button><button data-go="library">Library</button></div>`);
      }
    }
    if (job.game && ["beacon", "store", "recheck"].includes(job.kind))
      details(job.game);
    if (!job.game && ["import", "brave", "download", "beacon"].includes(job.kind))
      openModal(`<h2>Game not added</h2><p>${esc(job.message)}</p><button class="primary" data-go="import">Choose another game</button>`);
  }
  if ($("#importResult")) $("#importResult").textContent = job.message;
  if (job.kind !== "startup" || job.message !== "0 added · 0 skipped")
    toast(job.message);
}
function details(id) {
  const g = game(id);
  if (!g) return;
  if (g.system === "steam")
    return openModal(
      `<div class="eyebrow">Steam · ${g.installed ? bytes(g.size) : "Not installed"}</div><h2>${esc(g.name)}</h2>${art(g)}<p>Uses the active Steam account and Steam saves. Runs outside the OMNIS sandbox.</p><div class="actions"><button class="primary" data-play="${g.id}">${playLabel(g)}</button><button data-favorite="${g.id}">${g.favorite ? "Unfavorite" : "Favorite"}</button>${g.installed ? `<button data-manage="${g.id}">Manage storage</button>` : ""}</div>`,
    );
  openModal(
    `<div class="eyebrow">${esc(label(g))} · ${bytes(g.size)}</div><h2>${esc(pretty(g))}</h2>${art(g)}${storageInfo(g)}${g.system === "switch2" ? `<p>${catalog(g) ? "Library only. Import a complete .nup game to play on Switch 2." : "Eglantine · Experimental Switch 2 support requires Vulkan. Compatibility varies by game."}</p>` : ""}<p>${Math.floor(g.seconds / 60)} min played · ${esc(isInside(g) ? "In OMNIS" : routeLabel(g))}</p>${g.route === "managed" ? `<p class="muted">${isInside(g) ? "Esc or Start + Select opens the pause menu." : "Runs in RetroArch’s window. Quit normally for auto-resume."}</p>` : ""}<div class="actions"><button class="primary" data-play="${id}" ${catalog(g) || g.scan_blocked ? "disabled" : ""}>${playLabel(g)}</button>${g.resume ? `<button data-cold="${id}">Start fresh…</button>` : ""}${state.supported?.[g.system] ? `<button data-runner="${id}">Use ${g.route === "managed" ? "standalone" : "RetroArch"}…</button>` : ""}${supportedSetup.includes(g.system) ? `<button data-setup="${g.system}">Console files</button>` : ""}<button data-go="engines">Engines</button>${g.backup ? `<button data-restore="${id}">Recover previous session…</button>` : ""}<button data-favorite="${id}">${icon("heart")}${g.favorite ? "Unfavorite" : "Favorite"}</button><button data-recheck="${id}">Check files</button><button data-refresh-cover="${id}">Retry cover</button><button data-artwork="${id}">Choose cover</button><button data-rename="${id}">Rename</button><button class="danger" data-remove="${id}">Remove from library</button></div>`,
  );
}
async function play(id, cold = false, player = null) {
  if (state.active && state.active !== id) {
    toast("Save and close the running game first, then select Play again.");
    return;
  }
  if (state.active === id) {
    toast("This game is already running. Switch to its window.");
    return;
  }
  try {
    if (!player && state.players?.length > 1) return choosePlayer(id, cold);
    if (game(id)?.system !== "steam") {
      openModal('<div class="eyebrow">Play</div><h2>Starting game</h2><progress></progress><p id="launch-step">Preparing emulator…</p>');
    }
    const timer = setInterval(async () => {
      if (!$("#launch-step")) return;
      try {
        const s = await api("status");
        const line = $("#launch-step");
        if (line) line.textContent = s.install?.running ? s.install.engine : s.job?.message || "Starting game…";
      } catch {}
    }, 900);
    const result = await api("play", {
      id,
      cold,
      player: player || state.player,
    }).finally(() => clearInterval(timer));
    if (result.steam) {
      closeModal();
      await refresh(true);
      toast(
        result.steam === "run"
          ? "Opening game in Steam…"
          : "Confirm installation in Steam.",
      );
      return;
    }
  } catch (e) {
    await refresh(true).catch(() => {});
    const system = game(id)?.system;
    if (supportedSetup.includes(system) && /^(PS2 needs|Console files needed)/.test(e.message))
      return consoleFiles(system, [id, cold, player || state.player], e.message);
    openModal(
      `<h2>Couldn’t start game</h2><p>${esc(e.message)}</p><div class="actions">${supportedSetup.includes(system) ? `<button data-setup="${system}">Console files</button>` : ""}${game(id) ? `<button data-play="${id}">Try again</button>` : ""}<button data-go="import">Add game</button><button data-go="home">Home</button></div>`,
    );
    return;
  }
  closeModal();
  selection = id;
  await refresh(true);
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

document.addEventListener(
  "click",
  action(async (e) => {
    const b = e.target.closest("button");
    if (!b || b.id === "fullscreen" || b.id === "closeModal") return;
    const d = b.dataset;
    if (d.people !== undefined) {
      go("settings");
      section = "people";
      settings();
      $("[data-edit-player]")?.focus();
    } else if (d.addPlayer !== undefined || d.editPlayer) {
      if (!$(".chooser")) pendingPlay = null;
      playerEditor(d.editPlayer);
    } else if (d.avatar) {
      draftPlayer.name = $("#player-name").value;
      draftPlayer.avatar = d.avatar;
      delete draftPlayer.picture;
      playerEditor(null, true);
      $('[data-avatar="' + d.avatar + '"]').focus();
    } else if (d.picture !== undefined) {
      draftPlayer.name = $("#player-name").value;
      await browse("photo");
    } else if (d.savePlayer !== undefined || d.selectPlayer) {
      const data = d.selectPlayer
        ? { select: d.selectPlayer }
        : { ...draftPlayer, name: $("#player-name").value.trim() };
      const result = await api("player", data);
      if (photos.has(result.id)) {
        URL.revokeObjectURL(photos.get(result.id));
        photos.delete(result.id);
      }
      await refresh(true);
      if (view === "settings") settingsBody();
      if (pendingPlay) {
        const p = pendingPlay;
        pendingPlay = null;
        await play(p.id, p.cold, result.id);
      } else closeModal();
    } else if (d.as) {
      const p = pendingPlay;
      pendingPlay = null;
      await play(p.id, p.cold, d.as);
    } else if (d.syncSteam !== undefined || d.ownedSteam !== undefined) {
      const key =
        d.ownedSteam !== undefined ? $("#steam-key").value.trim() : "";
      if (d.ownedSteam !== undefined && !key)
        throw Error("Enter a Steam Web API key.");
      if ($("#steam-key")) $("#steam-key").value = "";
      toast("Reading Steam library…");
      const result = await api("steam-connect", { key });
      await refresh();
      settingsBody();
      toast(result.count + " Steam games linked");
    } else if (d.unlinkSteam !== undefined) {
      await api("steam-disconnect", {});
      await refresh();
      filter = "all";
      settingsBody();
      toast("Steam disconnected");
    } else if (d.steamRemove) {
      await api("steam-uninstall", { id: d.steamRemove });
      closeModal();
      toast("Confirm in Steam, then refresh storage.");
    } else if (d.reloadStorage !== undefined) {
      if (state.steam) await api("steam-connect", {});
      await refresh();
      settingsBody();
    } else if (d.forget) {
      openModal(
        `<h2>Delete kept saves?</h2><p>This permanently deletes all players’ dedicated saves for ${esc(b.querySelector("span").textContent)}.</p><div class="actions"><button data-cancel-storage>Cancel</button><button class="danger" data-erase-saves="${esc(d.forget)}">Delete saves</button></div>`,
      );
    } else if (d.eraseSaves) {
      await api("forget-saves", { token: d.eraseSaves });
      closeModal();
      settingsBody();
      toast("Saves deleted");
    } else if (d.manage) manageGame(d.manage);
    else if (d.cancelStorage !== undefined) closeModal();
    else if (d.deleteKind) {
      const g = game(d.id),
        all = d.deleteKind === "all";
      openModal(
        `<h2>Remove ${esc(pretty(g))}?</h2><p>${all ? "This permanently deletes the OMNIS copy and every player's dedicated saves and resume points." : "The game copy will be deleted. Every player’s saves will stay on this device."}</p><div class="actions"><button data-cancel-storage>Cancel</button><button class="danger" data-confirm-remove="${g.id}" data-mode="${d.deleteKind}">${all ? "Delete game and saves" : "Delete game only"}</button></div>`,
      );
    } else if (d.brave !== undefined || d.braveAddress !== undefined) {
      const url = d.braveAddress !== undefined ? $("#website-url").value.trim() : d.brave;
      if (d.braveAddress !== undefined && !url) throw Error("Enter a website address.");
      await api("brave", { url });
      toast("Starting private Brave…");
    } else if (d.recheck) await beginImport("recheck", { id: d.recheck });
    else if (d.refreshCover) {
      await api("retry-cover", { id: d.refreshCover });
      covers.delete(d.refreshCover);
      render();
      details(d.refreshCover);
    } else if (d.decision) await answerImport(d.decision);
    else if (d.session) await session(d.session);
    else if (d.quick !== undefined) quick(d.quick);
    else if (d.applyLayout !== undefined) {
      const opts = {
        ...state.play_settings,
        layout: $("#live-layout").value,
        ratio: Number($("#live-ratio").value),
      };
      await api("live-layout", opts);
      state.play_settings = opts;
      quick("");
    } else if (d.section) {
      section = d.section;
      capturing = "";
      settingsBody();
      document
        .querySelectorAll("[data-section]")
        .forEach((el) => el.classList.toggle("active", el === b));
    } else if (d.feature) {
      const previous =
        e.detail && pointerSelection !== null ? pointerSelection : selection;
      pointerSelection = null;
      if (previous === d.feature) {
        if (catalog(game(d.feature))) details(d.feature);
        else await play(d.feature);
      } else if (selection !== d.feature) feature(game(d.feature));
    } else if (d.find !== undefined) {
      filter = "all";
      favorites = false;
      go("library");
      $("#search").focus();
    } else if (d.hide) {
      await api("emulator-launchers", { hide: d.hide === "yes" });
      toast("Shortcuts updated.");
    } else if (d.bind) {
      updatePanel();
      capturing = d.bind;
      const key = $('[data-bind="' + d.bind + '"]');
      key.focus();
      key.querySelector("kbd").textContent = "Press a key";
    } else if (d.preset) {
      const keys = { ...state.key_defaults };
      if (d.preset === "AZERTY")
        Object.assign(keys, { b: "W", y: "Q", l: "A", r: "Z" });
      if (d.preset === "QWERTZ") keys.b = "Y";
      await savePref({ keys });
      updatePanel();
      toast("Keyboard updated");
    } else if (d.powerMenu !== undefined) powerMenu();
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
        `<h2>Trash OMNIS data?</h2><p>This sends the OMNIS library, stored game copies, saves, emulator profiles and Games/OmniPlay inbox to the trash.</p><button class="danger" data-confirm-uninstall="all">Trash data and uninstall</button>`,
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
      else await picked(f.path);
    } else if (d.up !== undefined) await browse(pickerMode, listing.parent);
    else if (d.homeDir !== undefined) await browse(pickerMode);
    else if (d.here !== undefined) await picked(listing.path);
    else if (d.profile) {
      await api("profile", { value: d.profile });
      state.profile = d.profile;
      updatePanel();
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
    } else if (d.beacon !== undefined) await beginImport("beacon");
    else if (d.inbox !== undefined) await beginImport("inbox");
    else if (d.download !== undefined) {
      await beginImport("download", {
        url: $("#url").value.trim(),
        sha: $("#sha").value.trim(),
      });
    } else if (d.review !== undefined || d.dismiss !== undefined) {
      const path = state.review[d.review ?? d.dismiss].path;
      if (d.choice) await beginImport("import", { path, system: d.choice });
      else {
        await api("dismiss", { path });
        await refresh();
        $("#review").innerHTML = review();
      }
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
    } else if (d.artwork) {
      artworkId = d.artwork;
      await browse("art");
    } else if (d.store) {
      await beginImport("store", { id: d.store });
    } else if (d.play) await play(d.play);
    else if (d.getLink !== undefined) {
      go("import");
      $("#website-url").focus();
    } else if (d.setup !== undefined) await consoleFiles(d.setup);
    else if (d.setupDone !== undefined) closeModal();
    else if (d.setupBack !== undefined) await consoleFiles(setupSystem, setupRetry);
    else if (d.slot) {
      setupSlot = d.slot;
      try { await browse("console", setupFolder); }
      catch { await browse("console"); }
    } else if (d.pick) await browse(d.pick);
    else if (d.import) {
      const path = $("#path").value.trim(),
        system = $("#system").value;
      if (!path) throw Error("Choose a game file or folder.");
      await beginImport(d.import === "file" ? "import" : "scan", {
        path,
        system,
        ask_original: $("#ask-original").checked,
      });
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
      covers.delete(d.saveName);
      wallId = "";
      await refresh(true);
      details(d.saveName);
    } else if (d.remove) manageGame(d.remove);
    else if (d.confirmRemove) {
      await api("remove", { id: d.confirmRemove, mode: d.mode });
      closeModal();
      selection = "";
      await refresh(true);
      if (view === "settings") settingsBody();
      toast(d.mode === "unlink" ? "Listing removed" : "Game removed");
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
  const root = modal.open ? modal : pausedId ? $("#quick") : document;
  const items = [
    ...root.querySelectorAll("button:not([disabled]),input,select,summary"),
  ].filter((e) => e.getClientRects().length && e.offsetWidth > 0);
  if (!items.length) return;
  const current = document.activeElement;
  if (current?.dataset.feature && dy < 0) {
    $(".copy button:not(:disabled)")?.focus();
    return;
  }
  if (current?.closest(".copy") && dy > 0 && $("[data-feature]")) {
    $("[data-feature][aria-current=true]")?.focus();
    return;
  }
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
  if (capturing) {
    updatePanel();
    return;
  }
  if (modal.open) closeModal();
  else if (pausedId) {
    if (pausePage) quick("");
    else session("resume").catch((e) => toast(e.message));
  } else if (view !== "home") go("home");
}
let keys = new Set();
document.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && e.target.id === "website-url") {
    e.preventDefault();
    $("[data-brave-address]")?.click();
    return;
  }
  if (capturing) {
    e.preventDefault();
    if (!e.repeat) bindKey(e);
    return;
  }
  if (e.key === "Escape" && e.repeat) {
    e.preventDefault();
    return;
  }
  if (e.key === "F1" && pausedId) {
    e.preventDefault();
    if (!e.repeat) back();
    return;
  }
  if (
    !pausedId &&
    !modal.open &&
    view === "home" &&
    e.key === "ContextMenu" &&
    selection
  ) {
    e.preventDefault();
    details(selection);
    return;
  }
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
  if (["INPUT", "SELECT", "TEXTAREA"].includes(e.target.tagName)) {
    if (e.target.type === "range" && ["ArrowUp", "ArrowDown"].includes(e.key)) {
      e.preventDefault();
      focusMove(0, e.key === "ArrowUp" ? -1 : 1);
    }
    return;
  }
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
const pads = () =>
  window.nativePads?.length
    ? nativePads.map(([buttons, axes], index) => ({
        index,
        buttons: buttons.map((pressed) => ({ pressed })),
        axes,
        id: "Controller " + (index + 1),
      }))
    : Array.from(navigator.getGamepads?.() || []).filter(Boolean);
function controller(t) {
  const list = pads(),
    badge = list.length ? list.length + " connected" : "Keyboard";
  if ($("#hints").dataset.pad !== badge) {
    $("#hints").dataset.pad = badge;
    $("#hints").innerHTML = list.length
      ? "<kbd>LB</kbd><kbd>RB</kbd> Switch <kbd>A</kbd> Select <kbd>B</kbd> Back"
      : "<kbd>↑↓←→</kbd> Navigate <kbd>Enter</kbd> Select <kbd>Esc</kbd> Back";
  }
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
    if (
      !document.hasFocus() ||
      busy ||
      moved ||
      state.hosted ||
      (state.integrated && !pausedId)
    )
      continue;
    if (!pausedId && !modal.open && view === "home" && edge(3) && selection) {
      details(selection);
      moved = true;
      continue;
    }
    if (edge(1)) {
      back();
      moved = true;
      continue;
    }
    if (demo) {
      if (edge(9)) demo.paused = !demo.paused;
      continue;
    }
    if (!modal.open && !pausedId && (edge(4) || edge(5))) {
      const tabs = [...document.querySelectorAll("header [data-view]")].filter(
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
      if (a?.type === "range" && x) {
        if (x > 0) a.stepUp();
        else a.stepDown();
        a.dispatchEvent(new Event("input", { bubbles: true }));
        a.dispatchEvent(new Event("change", { bubbles: true }));
      } else if (a?.tagName === "SELECT" && x) {
        a.selectedIndex =
          (a.selectedIndex + x + a.options.length) % a.options.length;
        a.dispatchEvent(new Event("change", { bubbles: true }));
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
  if (state.integrated && !pausedId)
    setTimeout(() => requestAnimationFrame(controller), 150);
  else requestAnimationFrame(controller);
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
  hideMenuPointer();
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
      const missedLeft = x < 0;
      if (missedLeft) other++;
      else score++;
      x = 280;
      by = 160;
      vx = missedLeft ? -3.5 : 3.5;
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
    if (state.integrated && !pausedId)
      setTimeout(() => requestAnimationFrame(controller), 150);
    else requestAnimationFrame(controller);
    pollTimer = setInterval(() => {
      if (!busy) poll().catch((e) => toast(e.message));
    }, 850);
  } catch (e) {
    main.textContent = e.message + " Restart OMNIS.";
  }
})();
