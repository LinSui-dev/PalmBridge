const $ = (id) => document.getElementById(id);
const surface = $("surface"),
  video = $("screenVideo"),
  camera = $("camera");
let pc,
  dc,
  broker,
  timeout,
  generation = 0,
  busy = false;
let token = JSON.parse(localStorage.device || "null");
const SIGNAL = "wss://broker.emqx.io:8084/mqtt";
let standby = null,
  expiry;
function discardStandby() {
  clearTimeout(expiry);
  const old = standby;
  standby = null;
  old?.end(true);
}
function prepareSignal() {
  if (!token || busy || standby || document.hidden) return;
  const client = (standby = mqtt.connect(SIGNAL, {
    reconnectPeriod: 0,
    connectTimeout: 9000,
  }));
  const clear = () => {
    if (standby === client) discardStandby();
  };
  client.once("error", clear);
  client.once("close", clear);
  expiry = setTimeout(clear, 45000);
}
document.addEventListener("visibilitychange", () =>
  document.hidden ? discardStandby() : prepareSignal(),
);
function home(message) {
  if (!token) discardStandby();
  else if (!busy) prepareSignal();
  window.LocalNetwork?.landscape(false);
  $("scanner").hidden = true;
  $("desk").hidden = true;
  $("home").hidden = false;
  $("headline").textContent = token ? "我的电脑" : "连接你的电脑";
  $("start").textContent = busy ? "取消" : token ? "连接电脑" : "扫码绑定";
  $("status").textContent =
    message || (token ? "请保持电脑端运行。" : "扫描电脑端显示的配对码");
  $("settings").hidden = !token || busy;
  $("device").close();
  $("wake").hidden = $("forget").hidden = !token || busy;
  $("macForm").hidden = true;
}
home();
$("settings").onclick = () => $("device").showModal();
$("done").onclick = () => $("device").close();
$("cancelScan").onclick = () => end("已取消扫码");
window.handleBack = () => {
  if ($("device").open) {
    $("device").close();
    return true;
  }
  if (!$("extras").hidden || !$("editor").hidden) {
    $("extras").hidden = $("editor").hidden = true;
    return true;
  }
  if (!$("scanner").hidden || (busy && $("desk").hidden)) {
    end("已取消");
    return true;
  }
  if (!$("desk").hidden) {
    end("连接已断开");
    return true;
  }
  return false;
};
window.pauseClient = () => {
  release();
  if (camera.srcObject) end("扫码已暂停");
};
function stopCamera() {
  $("scanner").hidden = true;
  $("torch").hidden = true;
  camera.srcObject?.getTracks().forEach((t) => t.stop());
  camera.srcObject = null;
  camera.hidden = true;
}
function end(message) {
  stopPointer();
  generation++;
  busy = false;
  clearTimeout(timeout);
  stopCamera();
  release();
  send(["bye"]);
  dc = null;
  pc?.close();
  broker?.end(true);
  pc = broker = null;
  video.srcObject = null;
  $("extras").hidden = $("editor").hidden = true;
  home(message);
}
$("leave").onclick = () => end("连接已断开");
$("forget").onclick = () => {
  if (confirm("忘记后需要在电脑端重置配对。")) {
    localStorage.clear();
    token = null;
    home();
  }
};
$("wake").onclick = () => {
  $("mac").value = localStorage.mac || "";
  $("macForm").hidden = false;
};
$("macForm").onsubmit = (e) => {
  e.preventDefault();
  localStorage.mac = $("mac").value.trim();
  home(
    LocalNetwork.send(localStorage.mac)
      ? "已发送唤醒包，请稍后连接。"
      : "请检查网卡地址和网络。",
  );
};
$("start").onclick = async () => {
  if (busy) return end("已取消");
  busy = true;
  const g = ++generation;
  home(token ? "正在连接" : "将镜头对准二维码");
  try {
    if (token) return await connect(token, g);
    $("home").hidden = true;
    $("scanner").hidden = false;
    const stream = await navigator.mediaDevices.getUserMedia({
      video: { facingMode: "environment" },
    });
    if (g !== generation) return stream.getTracks().forEach((t) => t.stop());
    const track = stream.getVideoTracks()[0];
    if (track.getCapabilities?.().torch) {
      const light = $("torch");
      let on = false;
      light.hidden = false;
      light.textContent = "打开手电筒";
      light.onclick = async () => {
        try {
          await track.applyConstraints({ advanced: [{ torch: !on }] });
          on = !on;
          light.textContent = on ? "关闭手电筒" : "打开手电筒";
        } catch {
          light.hidden = true;
        }
      };
    }
    camera.hidden = false;
    camera.srcObject = stream;
    await camera.play();
    const canvas = document.createElement("canvas"),
      ctx = canvas.getContext("2d", { willReadFrequently: true });
    const w = (canvas.width = camera.videoWidth),
      h = (canvas.height = camera.videoHeight);
    while (g === generation) {
      ctx.drawImage(camera, 0, 0);
      const qr = jsQR(ctx.getImageData(0, 0, w, h).data, w, h);
      if (qr) {
        const t = JSON.parse(qr.data);
        if (!/^[0-9a-f]{32}$/.test(t.room) || atob(t.key).length !== 32)
          throw Error();
        stopCamera();
        return await connect(t, g);
      }
      await new Promise((r) => setTimeout(r, 180));
    }
  } catch {
    if (g === generation)
      end("无法配对，请检查相机权限、二维码和 WebView 版本。");
  }
};
const bytes = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
const encode = (b) => btoa(String.fromCharCode(...b));
async function connect(t, g) {
  home("正在联系协调服务…");
  let failure = "无法联系协调服务，请检查网络是否允许 WSS 8084 端口。";
  timeout = setTimeout(() => end(failure), 35000);
  const key = await crypto.subtle.importKey(
    "raw",
    bytes(t.key),
    "AES-GCM",
    false,
    ["encrypt", "decrypt"],
  );
  if (g !== generation) return;
  const p = (pc = new RTCPeerConnection({
    iceServers: [
      {
        urls: ["stun:stun.cloudflare.com:3478", "stun:stun.l.google.com:19302"],
      },
    ],
  }));
  const videoRx = p.addTransceiver("video", { direction: "recvonly" });
  const supported = RTCRtpReceiver.getCapabilities?.("video")?.codecs;
  if (supported && videoRx.setCodecPreferences) {
    const rank = (c) => (c.mimeType.toLowerCase() === "video/h264" ? 0 : 1);
    videoRx.setCodecPreferences(
      [...supported].sort((a, b) => rank(a) - rank(b)),
    );
  }
  const channel = (dc = p.createDataChannel("input"));
  channel.onclose = () => {
    if (g === generation) end($("desk").hidden ? failure : "电脑已断开");
  };
  channel.onopen = () => {
    if (g !== generation) return;
    if (!token) send(["bind"]);
    else ready();
  };
  let replacement;
  function ready() {
    clearTimeout(timeout);
    broker?.end(true);
    broker = null;
    window.LocalNetwork?.landscape(true);
    $("home").hidden = true;
    $("desk").hidden = false;
    fit();
    send(["ready"]);
    startPointer();
  }
  channel.onmessage = (e) => {
    if (g !== generation) return;
    const [op, v, y, seq, width, height] = JSON.parse(e.data);
    if (op === "position") syncPointer(v, y, seq, width, height);
    if (op === "token" && !token) {
      replacement = v;
      send(["accept", v.room]);
    }
    if (op === "saved" && replacement) {
      localStorage.device = JSON.stringify(replacement);
      token = replacement;
      ready();
    }
    if (op === "cursor" && !direct && zoom > 1) follow(v, y);
  };
  p.ontrack = (e) => {
    if (g === generation) {
      if ("playoutDelayHint" in e.receiver) e.receiver.playoutDelayHint = 0;
      if ("jitterBufferTarget" in e.receiver) e.receiver.jitterBufferTarget = 0;
      video.srcObject = new MediaStream([e.track]);
      video.play();
    }
  };
  p.onconnectionstatechange = () => {
    if (g === generation && p.connectionState === "failed")
      end($("desk").hidden ? failure : "连接中断，请重新连接。");
  };
  const topic = "palmbridge/" + t.room + "/",
    nonce = crypto.randomUUID();
  clearTimeout(expiry);
  const client = (broker =
    standby || mqtt.connect(SIGNAL, { reconnectPeriod: 0 }));
  standby = null;
  client.on("error", () => {
    if (g === generation && broker) end("协调服务不可用，请换网重试。");
  });
  // Start gathering while the broker handshakes. Keep late public candidates.
  let published = false,
    chain = Promise.resolve();

  let answered = false;
  async function publish(fields) {
    const iv = crypto.getRandomValues(new Uint8Array(12));
    const body = JSON.stringify({ ...fields, nonce, time: Date.now() / 1000 });
    const data = await crypto.subtle.encrypt(
      { name: "AES-GCM", iv },
      key,
      new TextEncoder().encode(body),
    );
    if (g === generation && broker === client)
      client.publish(
        topic + "offer",
        encode([...iv, ...new Uint8Array(data)]),
        { qos: 1 },
      );
  }
  function enqueue(fields) {
    chain = chain
      .then(() => publish(fields))
      .catch(() => {
        if (g === generation && broker === client)
          end("网络地址发送失败，请重试。");
      });
  }
  p.onicecandidate = ({ candidate: c }) => {
    if (g !== generation || broker !== client) return;
    if (c && !c.candidate) return;
    const fields = {
      type: "candidate",
      candidate: c?.candidate ?? null,
      mid: c?.sdpMid,
      index: c?.sdpMLineIndex,
    };
    if (published) enqueue(fields);
  };
  const preparing = p
    .createOffer()
    .then((o) => p.setLocalDescription(o))
    .then(() => new Promise((resolve) => setTimeout(resolve, 180)))
    .catch(() => false);
  const subscribe = () =>
    client.subscribe(topic + "answer", { qos: 1 }, async (err) => {
      if (g !== generation || err) return;
      failure = "未收到电脑应答。请检查电脑端是否在线、两端时间和配对状态。";
      home("正在等待电脑应答…");
      if ((await preparing) === false) {
        if (g === generation) end("无法发起连接，请更新系统 WebView。");
        return;
      }
      if (g !== generation) return;
      const sdp = p.localDescription.sdp;
      enqueue({ type: "offer", sdp });
      published = true;
      for (const delay of [1800, 4600, 9500, 16000]) {
        setTimeout(() => {
          if (
            !answered &&
            g === generation &&
            broker === client &&
            p.localDescription
          )
            enqueue({ type: "offer", sdp: p.localDescription.sdp });
        }, delay);
      }
    });
  if (client.connected) subscribe();
  else client.once("connect", subscribe);
  client.on("message", async (_, msg) => {
    if (g !== generation || msg.length > 100000) return;
    try {
      const data = bytes(msg.toString()),
        body = await crypto.subtle.decrypt(
          { name: "AES-GCM", iv: data.slice(0, 12) },
          key,
          data.slice(12),
        );
      const res = JSON.parse(new TextDecoder().decode(body));
      if (
        !answered &&
        res.nonce === nonce &&
        res.type === "answer" &&
        g === generation
      ) {
        answered = true;
        failure =
          {
            off: "直连失败，请在电脑端设置备用 TURN 中继。",
            unavailable: "直连失败，电脑未获得中继地址。请检查中继账号和网络。",
            invalid: "直连失败，电脑端中继配置无法读取，请重新保存。",
            ready: "直连和中继均未接通，请检查移动网络或换网重试。",
          }[res.relay] || "直连失败，请更新电脑端后重试。";
        home(
          res.relay === "ready"
            ? "正在连接，备用中继已就绪…"
            : "正在建立点对点连接…",
        );
        try {
          await p.setRemoteDescription(res);
        } catch {
          if (g === generation) end("媒体协商失败，请更新双端版本。");
        }
      }
    } catch {}
  });
}
function send(event) {
  if (dc?.readyState === "open") dc.send(JSON.stringify(event));
}
