// Private state stays in the Android Keystore-backed vault.
const vault = window.Vault;
const stored = vault?.read();
const book = JSON.parse(stored || "{}");
book.list ??= [];
let editing,
  refreshing = false,
  revision = 0;
const states = new Map();
function persist() {
  revision++;
  return stored != null && !!vault?.write(JSON.stringify(book));
}
function randomHex(bytes) {
  return Array.from(crypto.getRandomValues(new Uint8Array(bytes)), (n) =>
    n.toString(16).padStart(2, "0"),
  ).join("");
}
function normalizeID(s) {
  const n = s.normalize("NFC").trim();
  if (!n || [...n].length > 64 || /[\p{Cc}\p{Cf}\p{Cs}]/u.test(n))
    throw Error("ID 需为 1–64 个可见字符");
  return n;
}
// Local-only identity. Never reuse a legacy registration secret for lookup.
const uid = book.me?.uid || randomHex(16);
book.me = {
  uid,
  name: book.me?.name || "Android · " + uid.slice(-6),
  url: book.me?.url || "",
  lookup: book.me?.lookup || randomHex(32),
};
if (stored != null) persist();
const defaults = fetch("vendor/directory-pin.json")
  .then((r) => r.json())
  .then((pin) => pin.url)
  .catch(() => "");
async function directory(op, fields) {
  const url = book.me.url || (await defaults);
  if (!url) throw Error("未配置目录，请扫码或在本机设置中填写目录地址");
  const data = { local: true, secret: book.me.lookup, ...fields };
  const help = () => viaComputer(url, op, data);
  const direct = async (retry = true) => {
    const controller = new AbortController(),
      timer = setTimeout(
        () => controller.abort(),
        book.list.length ? 3500 : 9000,
      );
    try {
      const res = await fetch(url + "/" + op, {
        method: "POST",
        redirect: "error",
        credentials: "omit",
        headers: { "Content-Type": "application/json" },
        signal: controller.signal,
        body: JSON.stringify(data),
      });
      const result = await res.json();
      if (res.status >= 500) {
        if (retry !== true) throw Error();
        await new Promise((resolve) => setTimeout(resolve, 450));
        return direct(false);
      }
      assistFirstUntil = 0;
      return { status: res.status, body: result };
    } finally {
      clearTimeout(timer);
    }
  };
  let response;
  try {
    if (assistFirstUntil > Date.now() && book.list.length)
      response = await help().catch(() => direct());
    else response = await direct().catch(help);
  } catch {
    throw Error("目录暂不可达，请扫码或选择已保存的电脑。");
  }
  if (response.status !== 200)
    throw Error(response.body.error || "目录暂不可用");
  return response.body;
}
function rememberPC(t) {
  if (!t.uid || !t.name) return false;
  const old = book.list.find((x) => x.uid === t.uid);
  const prev = book.list;
  book.list = [
    { ...old, ...t, last: Date.now() },
    ...prev.filter((x) => x.uid !== t.uid),
  ];
  if (persist()) return true;
  book.list = prev;
  return false;
}
function initDevices() {
  $("identity").onclick = () => {
    $("endpoint").value = book.me.url;
    $("setupError").textContent = "";
    $("setup").showModal();
  };
  $("dismissSetup").onclick = () => $("setup").close();
  $("saveDirectory").onclick = () => {
    const url = $("endpoint").value.trim().replace(/\/+$/, "");
    if (url && !/^https:\/\/[a-z0-9.-]+(:\d+)?$/i.test(url)) {
      $("setupError").textContent = "请填写 HTTPS 目录地址";
      return;
    }
    const old = book.me.url;
    book.me.url = url;
    if (stored == null || !persist()) {
      book.me.url = old;
      $("setupError").textContent = "无法保存，请检查手机存储";
      return;
    }
    states.clear();
    $("setup").close();
    home();
  };
  $("scan").onclick = () => {
    if (!busy) begin();
  };
  $("start").onclick = () => {
    if (busy) return end("已取消");

    if (!$("target").value.trim()) return begin();

    try {
      const id = normalizeID($("target").value);
      $("passwordTitle").textContent = "连接 " + id;
      $("password").value = "";
      $("passwordBox").showModal();
      $("password").focus();
    } catch (e) {
      $("status").textContent = e.message;
    }
  };
  $("cancelLogin").onclick = () => $("passwordBox").close();
  $("passwordBox").onclose = () => {
    $("password").value = "";
  };
  $("login").onclick = () => {
    const pwd = $("password").value;
    $("passwordBox").close();
    begin(null, normalizeID($("target").value), pwd);
  };
  $("saveAlias").onclick = () => {
    editing.alias = $("alias").value.trim();
    persist();
    home();
  };
  $("refresh").onclick = () => refreshDevices(true);
  let startY = null;
  $("home").addEventListener(
    "touchstart",
    (e) => {
      startY = $("home").scrollTop <= 0 ? e.touches[0].clientY : null;
    },
    { passive: true },
  );
  $("home").addEventListener("touchend", (e) => {
    if (startY != null && e.changedTouches[0].clientY - startY > 85)
      refreshDevices(true);
    startY = null;
  });
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) refreshDevices();
  });
  setInterval(() => refreshDevices(), 15000);
}
function renderDevices() {
  const list = $("computerList");
  list.replaceChildren();

  for (const el of ["identity", "scan", "target", "remember", "refresh"])
    $(el).disabled = busy;
  if (!book.list.length)
    list.textContent = "还没有电脑。扫码或输入 ID 连接后，可在这里快速访问。";
  for (const pc of [...book.list].sort((a, b) => b.last - a.last)) {
    const row = document.createElement("div"),
      open = document.createElement("button"),
      more = document.createElement("button"),
      title = document.createElement("strong"),
      meta = document.createElement("small");
    title.textContent = pc.alias || pc.name;
    const state = states.get(pc.uid) || "状态未知";
    meta.textContent = [
      pc.alias ? pc.name : "",
      state,
      pc.last ? new Date(pc.last).toLocaleString() : "",
    ]
      .filter(Boolean)
      .join(" · ");
    open.append(title, meta);
    open.dataset.online = String(state === "在线");
    open.onclick = () => {
      if (!busy) begin(pc);
    };
    more.textContent = "•••";
    more.setAttribute("aria-label", "管理 " + pc.name);
    more.onclick = () => {
      editing = pc;
      $("deviceName").textContent = pc.name;
      $("alias").value = pc.alias || "";
      $("wake").hidden = $("forget").hidden = false;
      $("device").showModal();
    };
    open.disabled = more.disabled = busy;
    row.append(open, more);
    list.append(row);
  }
}
async function refreshDevices(manual = false) {
  if (busy || refreshing || document.hidden || $("home").hidden) return;
  if (!book.list.length) {
    if (manual) $("status").textContent = "还没有已保存的电脑";
    return;
  }
  const rev = revision;
  refreshing = true;
  $("refresh").textContent = "刷新中";
  try {
    const rows = [];
    for (let i = 0; i < book.list.length; i += 100)
      rows.push(
        ...(
          await directory("status", {
            ids: book.list.slice(i, i + 100).map((p) => p.uid),
          })
        ).devices,
      );
    if (rev !== revision || busy || document.hidden) return;
    states.clear();
    let changed = false;
    for (const r of rows) {
      const pc = book.list.find((x) => x.uid === r.uid);
      if (pc && pc.name !== r.name) {
        pc.name = r.name;
        changed = true;
      }
      states.set(r.uid, r.online ? "在线" : "离线");
    }
    if (changed) persist();
    if (manual) $("status").textContent = "已刷新设备状态";
  } catch {
    states.clear();
    if (manual && !busy) $("status").textContent = "暂时无法刷新，仍可尝试连接";
  } finally {
    refreshing = false;
    $("refresh").textContent = "刷新";
    if (!busy) renderDevices();
  }
}
