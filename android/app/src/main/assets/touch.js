let direct = false,
  dragging = false,
  zoom = 1,
  x = 0,
  y = 0,
  w = 0,
  h = 0;
const clamp = (v, l, r) => Math.max(l, Math.min(v, r));
const marker = document.createElement("div");
marker.id = "cursor";
marker.hidden = true;
surface.append(marker);
let pointer = null,
  serial = 0,
  poll,
  lastMotion = 0,
  fraction = [0, 0];
function startPointer() {
  stopPointer();
  send(["pointer", serial]);
  poll = setInterval(() => {
    if (pointer && !gesture && performance.now() - lastMotion > 250)
      send(["pointer", serial]);
  }, 250);
}
function stopPointer() {
  clearInterval(poll);
  pointer = null;
  serial++;
  marker.hidden = true;
  fraction = [0, 0];
}
function drawPointer() {
  if (!pointer || !w || !h) return;
  marker.hidden = false;
  marker.style.transform =
    "translate3d(" +
    (x + pointer.u * w) +
    "px," +
    (y + pointer.v * h) +
    "px,0)";
}
function syncPointer(u, v, seq, width, height) {
  if (serial !== seq || width < 2 || height < 2) return;
  const sx = clamp(u, 0, 1),
    sy = clamp(v, 0, 1);
  const moved =
    !pointer ||
    Math.abs(sx - pointer.u) * width > 1 ||
    Math.abs(sy - pointer.v) * height > 1;
  pointer = { u: sx, v: sy, width, height };
  if (moved && !direct && zoom > 1 && !gesture) follow(sx, sy);
  drawPointer();
}
function position(u, v) {
  if (!pointer) {
    send(["point", u, v]);
    return;
  }
  pointer.u = clamp(u, 0, 1);
  pointer.v = clamp(v, 0, 1);
  lastMotion = performance.now();
  if (!direct && zoom > 1) follow(pointer.u, pointer.v);
  drawPointer();
  send(["point", pointer.u, pointer.v, ++serial]);
}
function moveBy(dx, dy) {
  const speed = Math.min(4, 0.62 + Math.hypot(dx, dy) / 11) / zoom;
  const delta = [dx, dy].map((value, i) => {
    const exact = value * speed + fraction[i];
    const pixels = Math.round(exact);
    fraction[i] = exact - pixels;
    return pixels;
  });
  if (!delta[0] && !delta[1]) return;
  if (pointer)
    position(
      pointer.u + delta[0] / (pointer.width - 1),
      pointer.v + delta[1] / (pointer.height - 1),
    );
  else send(["move", ...delta]);
}
function layout() {
  const width = surface.clientWidth,
    height = surface.clientHeight;
  if (!video.videoWidth || !width || !height) return;
  const scale =
    Math.min(width / video.videoWidth, height / video.videoHeight) * zoom;
  w = video.videoWidth * scale;
  h = video.videoHeight * scale;
  x = w <= width ? (width - w) / 2 : clamp(x, width - w, 0);
  y = h <= height ? (height - h) / 2 : clamp(y, height - h, 0);
  const style = video.style;
  if (style.width !== w + "px") style.width = w + "px";
  if (style.height !== h + "px") style.height = h + "px";
  if (style.left !== x + "px") style.left = x + "px";
  if (style.top !== y + "px") style.top = y + "px";
  drawPointer();
}
function fit() {
  zoom = 1;
  x = y = 0;
  layout();
}
function follow(u, v) {
  const a = surface.clientWidth,
    b = surface.clientHeight;
  x += clamp(x + u * w, a * 0.15, a * 0.85) - (x + u * w);
  y += clamp(y + v * h, b * 0.15, b * 0.85) - (y + v * h);
  layout();
}
new ResizeObserver(layout).observe(surface);
video.onresize = layout;
function point(t) {
  const rect = video.getBoundingClientRect();
  const u = (t.clientX - rect.left) / rect.width,
    v = (t.clientY - rect.top) / rect.height;
  if (!(u >= 0 && u <= 1 && v >= 0 && v <= 1)) return false;
  position(u, v);
  return true;
}
let gesture, hold;
function release() {
  clearTimeout(hold);
  gesture = null;
  dragging = false;
  $("drag").classList.remove("active");
  send(["release"]);
}
document.addEventListener("visibilitychange", () => {
  if (document.hidden) release();
});
$("drag").onclick = () => {
  if (dragging) return release();
  dragging = true;
  send(["down"]);
  $("drag").classList.add("active");
};
$("mode").onclick = () => {
  release();
  fraction = [0, 0];
  direct = !direct;
  $("mode").querySelector("span").textContent = direct ? "触屏" : "触控板";
  $("mode").classList.toggle("active", direct);
  $("drag").hidden = direct;
};
$("fit").onclick = fit;
$("right").onclick = () => send(["right"]);
$("more").onclick = () => {
  $("extras").hidden = !$("extras").hidden;
  $("editor").hidden = true;
};
function syncKeyboard() {
  const shown = !$("editor").hidden;
  $("keyboard").classList.toggle("active", shown);
  $("keyboard").setAttribute("aria-pressed", String(shown));
}
new MutationObserver(syncKeyboard).observe($("editor"), {
  attributeFilter: ["hidden"],
});
syncKeyboard();
$("keyboard").onclick = () => {
  $("extras").hidden = true;
  $("editor").hidden = !$("editor").hidden;
  if (!$("editor").hidden) $("entry").focus();
};
$("editor").onsubmit = (e) => {
  e.preventDefault();
  const input = $("entry");
  send(input.value ? ["text", input.value] : ["keys", 13]);
  input.value = "";
  input.focus();
};
for (const [label, ...keys] of [
  ["复制", 17, 67],
  ["粘贴", 17, 86],
  ["撤销", 17, 90],
  ["切换窗口", 18, 9],
  ["Esc", 27],
  ["Tab", 9],
  ["退格", 8],
  ["Enter", 13],
  ["←", 37],
  ["↑", 38],
  ["↓", 40],
  ["→", 39],
]) {
  const button = document.createElement("button");
  button.textContent = label;
  button.onclick = () => send(["keys", ...keys]);
  $("extras").append(button);
}
function sample(touches) {
  const [a, b = a] = touches;
  return {
    n: touches.length,
    u: (a.clientX + b.clientX) / 2,
    v: (a.clientY + b.clientY) / 2,
    d: Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY),
  };
}
surface.ontouchstart = (e) => {
  e.preventDefault();
  clearTimeout(hold);
  if (gesture?.action === "drag") release();
  const t = sample(e.touches);
  gesture = { ...t, start: t, wheel: 0, action: "" };
  if (direct && t.n === 1)
    hold = setTimeout(() => {
      if (gesture && !gesture.action && point(e.touches[0])) {
        send(["right"]);
        gesture.action = "held";
      }
    }, 520);
};
surface.ontouchmove = (e) => {
  e.preventDefault();
  const g = gesture;
  if (!g || e.touches.length !== g.n) return;
  const t = sample(e.touches),
    dx = t.u - g.u,
    dy = t.v - g.v;
  if (!g.action) {
    if (
      Math.hypot(dx, dy) < (t.n === 1 && !direct ? 2 : 4) &&
      Math.abs(t.d - g.d) < 6
    )
      return;
    clearTimeout(hold);
    if (t.n === 1) {
      if (direct && !point({ clientX: g.u, clientY: g.v })) {
        gesture = null;
        return;
      }
      g.action = direct ? "drag" : "move";
      if (direct) send(["down"]);
    } else if (t.n === 2)
      g.action = Math.abs(t.d - g.d) > Math.hypot(dx, dy) ? "zoom" : "scroll";
    else g.action = "pan";
  }
  if (g.action === "move") {
    moveBy(dx, dy);
  }
  if (g.action === "drag") point(e.touches[0]);
  if (g.action === "scroll") {
    g.wheel += dy;
    const steps = Math.trunc(g.wheel / 22);
    if (steps) {
      send(["wheel", steps * 120]);
      g.wheel -= steps * 22;
    }
  }
  if (g.action === "zoom") {
    const next = clamp((zoom * t.d) / Math.max(1, g.d), 1, 6);
    x = t.u - ((g.u - x) * next) / zoom;
    y = t.v - ((g.v - y) * next) / zoom;
    zoom = next;
    layout();
  }
  if (g.action === "pan") {
    x += dx;
    y += dy;
    layout();
  }
  Object.assign(g, t);
};
surface.ontouchend = (e) => {
  e.preventDefault();
  clearTimeout(hold);
  const g = gesture;
  gesture = null;
  if (!g) return;
  if (g.action === "drag") release();
  if (g.action || dragging) return;
  if (g.n === 1 && (!direct || point(e.changedTouches[0]))) send(["left"]);
  if (g.n === 2) send(["right"]);
  if (g.n === 3) $("keyboard").click();
};
surface.ontouchcancel = release;
function side(left) {
  $("desk").classList.toggle("left", left);
  $("switchSide").textContent = left ? "移至右侧" : "移至左侧";
  $("extras").hidden = true;
}
side(localStorage.side === "left");
$("switchSide").onclick = () => {
  const left = !$("desk").classList.contains("left");
  localStorage.side = left ? "left" : "right";
  side(left);
};
$("fold").onclick = () => {
  $("extras").hidden = $("editor").hidden = $("tools").hidden = true;
  $("expand").hidden = false;
};
$("expand").onclick = () => {
  $("expand").hidden = true;
  $("tools").hidden = false;
};
