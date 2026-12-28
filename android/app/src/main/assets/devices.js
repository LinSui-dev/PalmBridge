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
  return !!vault?.write(JSON.stringify(book));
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
async function directory(op, fields, me = book.me, qr = null) {
  if (!me?.url) throw Error("请先在手机身份中配置目录地址");
  const data = { uid: me.uid, secret: me.secret, ...fields };
  const help = () => viaComputer(me.url, op, data, qr);
  const direct = async () => {
    const controller = new AbortController(),
      timer = setTimeout(
        () => controller.abort(),
        book.list.length ? 3500 : 9000,
      );
    try {
      const res = await fetch(me.url + "/" + op, {
        method: "POST",
        redirect: "error",
        credentials: "omit",
        headers: { "Content-Type": "application/json" },
        signal: controller.signal,
        body: JSON.stringify(data),
      });
      const result = await res.json();
      if (res.status >= 500) throw Error();
      assistFirstUntil = 0;
      return { status: res.status, body: result };
    } finally {
      clearTimeout(timer);
    }
  };
  let response;
  try {
    if (qr) response = await help();
    else if (assistFirstUntil > Date.now() && book.list.length)
      response = await help().catch(direct);
    else response = await direct().catch(help);
  } catch {
    throw Error(
      qr
        ? "电脑协助失败，请确认电脑已登记且二维码有效。"
        : "目录暂不可达。可用新版电脑协助扫码，或直接连接已保存的电脑。",
    );
  }
  if (response.status !== 200)
    throw Error(response.body.error || "目录暂不可用");
  return response.body;
}
function setup() {
  const me = book.me;
  $("phoneName").value = me?.name || "";
  $("phoneName").disabled = !!me;
  $("endpoint").value = me?.url || "";
  $("endpoint").disabled = !!me?.url;
  $("register").hidden = $("assistSetup").hidden = !!me?.url;
  $("oldCode").hidden = !!me;
  $("setupError").textContent =
    stored == null ? "无法打开安全存储，请检查设备。" : "";
  $("setup").showModal();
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
  if (localStorage.device && !book.me) {
    $("directoryHint").textContent =
      "升级后需重新绑定电脑。只填写自己部署的目录地址，留空则仅支持扫码。";
    $("status").textContent = "多设备版本需要重新绑定电脑";
  }
  $("identity").onclick = setup;
  $("dismissSetup").onclick = () => $("setup").close();
  $("register").onclick = () => enroll(null);
  $("assistSetup").onclick = () => {
    try {
      normalizeID($("phoneName").value);
    } catch (e) {
      $("setupError").textContent = e.message;
      return;
    }
    $("setup").close();
    begin(null, null, null, async (qr) => {
      $("setup").showModal();
      await enroll(qr);
    });
  };
  async function enroll(qr) {
    if (stored == null) return;
    $("register").disabled =
      $("assistSetup").disabled =
      $("dismissSetup").disabled =
        true;
    $("setupError").textContent = qr ? "正在通过电脑登记…" : "正在联系目录…";
    try {
      if (qr) {
        if (!qr.url) throw Error("请在电脑上先登记目录");
        const entered = $("endpoint").value.trim().replace(/\/+$/, "");
        if (entered && entered !== qr.url)
          throw Error("二维码和填写的目录不一致");
        $("endpoint").value = qr.url;
      }
      const name = normalizeID($("phoneName").value),
        url = $("endpoint").value.trim().replace(/\/+$/, "");
      if (url && !/^https:\/\/[a-z0-9.-]+(:\d+)?$/i.test(url))
        throw Error("请使用 HTTPS 目录地址");
      const code = $("restoreCode").value.trim();
      if (code && !url) throw Error("恢复身份需要原目录地址");
      const me = {
        uid: book.me?.uid || randomHex(16),
        name,
        url,
        secret: randomHex(32),
      };
      const recovery = randomHex(32);
      if (url) {
        const r = await directory(
          code ? "recover" : "register",
          { kind: "phone", name, recovery, code },
          me,
          qr,
        );
        me.uid = r.uid;
      }
      const old = book.me;
      book.me = me;
      if (!persist()) {
        book.me = old;
        throw Error("安全存储不可用");
      }
      $("restoreCode").value = "";
      $("setup").close();
      home();
      if (url) {
        $("codeText").textContent = recovery;
        $("newCode").showModal();
      }
    } catch (e) {
      $("setupError").textContent = e.message;
    } finally {
      $("register").disabled =
        $("assistSetup").disabled =
        $("dismissSetup").disabled =
          false;
    }
  }
  $("newCode").oncancel = (e) => e.preventDefault();
  $("savedCode").onclick = () => {
    $("codeText").textContent = "";
    $("newCode").close();
  };
  $("scan").onclick = () => {
    if (!busy) book.me ? begin() : setup();
  };
  $("start").onclick = () => {
    if (busy) return end("已取消");
    if (!book.me) return setup();
    if (!$("target").value.trim()) return begin();
    if (!book.me.url) return setup();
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
  if (!book.me) setup();
}
function renderDevices() {
  const list = $("computerList");
  list.replaceChildren();
  $("identity").textContent = book.me?.name || "设置手机 ID";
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
  if (!book.me?.url || !book.list.length) {
    if (manual)
      $("status").textContent = book.me?.url
        ? "还没有已保存的电脑"
        : "仅扫码模式无法查询在线状态";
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
