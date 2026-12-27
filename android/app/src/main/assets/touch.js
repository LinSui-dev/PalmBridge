let direct = false,
  dragging = false,
  zoom = 1,
  x = 0,
  y = 0,
  w = 0,
  h = 0;
const clamp = (v, l, r) => Math.max(l, Math.min(v, r));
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
  Object.assign(video.style, {
    width: w + "px",
    height: h + "px",
    left: x + "px",
    top: y + "px",
  });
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
  send(["point", u, v]);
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
    if (Math.hypot(dx, dy) < 4 && Math.abs(t.d - g.d) < 6) return;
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
    const speed = Math.min(4, 0.85 + Math.hypot(dx, dy) / 9);
    send(["move", dx * speed, dy * speed]);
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
