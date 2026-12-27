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
function home(message) {
  window.LocalNetwork?.landscape(false);
  $("scanner").hidden = true;
  $("desk").hidden = true;
  $("home").hidden = false;
  $("headline").textContent = token ? "我的电脑" : "连接你的电脑";
  $("start").textContent = busy ? "取消" : token ? "连接电脑" : "扫码绑定";
  $("status").textContent =
    message ||
    (token ? "请保持电脑端运行。" : "扫描电脑端显示的配对码");
  $("wake").hidden = $("forget").hidden = !token || busy;
  $("macForm").hidden = true;
}
home();
$("cancelScan").onclick = () => end("已取消扫码");
window.handleBack = () => {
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
  timeout = setTimeout(
    () => end("连接超时。检查电脑状态、配对和网络，或切换网络后重试。"),
    35000,
  );
  const key = await crypto.subtle.importKey(
    "raw",
    bytes(t.key),
    "AES-GCM",
    false,
    ["encrypt", "decrypt"],
  );
  if (g !== generation) return;
  const p = (pc = new RTCPeerConnection({
    iceServers: [{ urls: "stun:stun.l.google.com:19302" }],
  }));
  p.addTransceiver("video", { direction: "recvonly" });
  const channel = (dc = p.createDataChannel("input"));
  channel.onclose = () => {
    if (g === generation) end("电脑已断开");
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
  }
  channel.onmessage = (e) => {
    if (g !== generation) return;
    const [op, v, y] = JSON.parse(e.data);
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
      video.srcObject = new MediaStream([e.track]);
      video.play();
    }
  };
  p.onconnectionstatechange = () => {
    if (g === generation && p.connectionState === "failed")
      end("无法直连，请更换网络。");
  };
  const topic = "palmbridge/" + t.room + "/",
    nonce = crypto.randomUUID();
  const client = (broker = mqtt.connect("wss://broker.emqx.io:8084/mqtt", {
    reconnectPeriod: 0,
  }));
  client.on("error", () => {
    if (g === generation && broker) end("协调服务不可用，请换网重试。");
  });
  client.on("connect", () =>
    client.subscribe(topic + "answer", async (err) => {
      if (g !== generation || err) return;
      home("正在尝试点对点直连…");
      try {
        await p.setLocalDescription(await p.createOffer());
        if (p.iceGatheringState !== "complete")
          await new Promise((r) => {
            p.onicegatheringstatechange = () => {
              if (p.iceGatheringState === "complete") r();
            };
            setTimeout(r, 5500);
          });
        if (g !== generation) return;
        const iv = crypto.getRandomValues(new Uint8Array(12));
        const body = JSON.stringify({
          type: "offer",
          sdp: p.localDescription.sdp,
          time: Date.now() / 1000,
          nonce,
        });
        const data = await crypto.subtle.encrypt(
          { name: "AES-GCM", iv },
          key,
          new TextEncoder().encode(body),
        );
        client.publish(
          topic + "offer",
          encode([...iv, ...new Uint8Array(data)]),
        );
      } catch {
        if (g === generation) end("无法发起连接，请更新系统 WebView。");
      }
    }),
  );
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
      if (res.nonce === nonce && res.type === "answer")
        await p.setRemoteDescription(res);
    } catch {}
  });
}
function send(event) {
  if (dc?.readyState === "open") dc.send(JSON.stringify(event));
}
