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
let token = null;
const SIGNAL = "wss://broker.emqx.io:8084/mqtt";
let standby = null,
  expiry;
function discardStandby() {
  clearTimeout(expiry);
  const old = standby;
  standby = null;
  old?.end(true);
}
function prepareSignal(explicit = false) {
  if (standby || document.hidden || (busy ? !explicit : !book.list.length)) return;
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
const recovery = $("recovery"),
  still = $("still");
function freezeView() {
  if (recovery.open) return;
  const rect = surface.getBoundingClientRect(),
    source = video.getBoundingClientRect();
  still.width = rect.width * devicePixelRatio;
  still.height = rect.height * devicePixelRatio;
  const ctx = still.getContext("2d");
  if (ctx && video.readyState >= 2) {
    ctx.scale(devicePixelRatio, devicePixelRatio);
    try {
      ctx.drawImage(
        video,
        source.left - rect.left,
        source.top - rect.top,
        source.width,
        source.height,
      );
    } catch {
      /* No decoded frame left on this track. */
    }
  }
  still.hidden = false;
  recovery.showModal();
}
function thawView() {
  if (!recovery.open) return;
  recovery.close();
  still.hidden = true;
  still.width = still.height = 0;
}
$("cancelRetry").onclick = () => end("已取消重连");
recovery.oncancel = (e) => {
  e.preventDefault();
  end("已取消重连");
};
function home(message) {
  if (recovery.open) {
    $("retryStatus").textContent = message;
    return;
  }
  if (!book.list.length && !busy) discardStandby();
  else if (!busy) prepareSignal();
  window.LocalNetwork?.landscape(false);
  $("scanner").hidden = true;
  $("desk").hidden = true;
  $("home").hidden = false;
  $("status").textContent = message || "";
  $("settings").hidden = true;
  renderDevices();
  if (!busy) refreshDevices();
  $("device").close();
  $("forget").hidden = !token || busy;
}
home();
initDevices();
$("settings").onclick = () => $("device").showModal();
$("done").onclick = () => $("device").close();
$("cancelScan").onclick = () => end("已取消扫码");
window.handleBack = () => {
  if (recovery.open) {
    end("已取消重连");
    return true;
  }
  for (const id of ["setup", "passwordBox"]) {
    if ($(id).open) {
      $(id).close();
      return true;
    }
  }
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
let pendingPoint;
let flow,
  attempt = 0,
  retries = 0,
  connectedOnce = false;
let retryTimer, networkTimer, statsTimer, graceTimer;
let mode = localStorage.quality || "auto";
function chooseQuality(value) {
  mode = localStorage.quality = value;
  for (const b of $("quality").children)
    b.setAttribute("aria-pressed", String(b.dataset.mode === value));
  send(["quality", mode, false]);
}
for (const b of $("quality").children)
  b.onclick = () => chooseQuality(b.dataset.mode);
chooseQuality(mode);

// Opt-in in the local test harness. Never retain addresses, SDP or inputs.
const samples = [];
const trial = window.LocalNetwork?.trial?.() === true;
const experiment = name => (localStorage.getItem(name) ?? (trial ? "1" : "0")) === "1";
const pointBudget = experiment("coalesceMoves") ? 0 : 256;
let trace, startedAt, probeAt, waitingRetry;
function mark(stage) {
  if (trace && !(stage in trace)) trace[stage] = Math.round(performance.now() - startedAt);
}
function selectedPath(stats) {
  for (const t of stats.values()) {
    const pair = stats.get(t.selectedCandidatePairId);
    if (!pair || t.type !== "transport") continue;
    const types = [pair.localCandidateId, pair.remoteCandidateId]
      .map(id => stats.get(id)?.candidateType);
    return types.includes("relay") ? "relay" :
      types.every(v => ["srflx","host","prflx"].includes(v)) ? "direct" : "unknown";
  }
  return "unknown";
}
function watchVideo(p, g) {
  let prev,
    lastFrame = performance.now(),
    sampling = false, slowSince = null, feedbackAt = performance.now();
  const fast = experiment("fastFeedback");
  statsTimer = setInterval(async () => {
    if (document.hidden) {
      lastFrame = performance.now();
      prev = null;
      return;
    }
    if (sampling || g !== generation) return;
    sampling = true;
    try {
      const stats = await p.getStats();
      if (g !== generation) return;
      const now = performance.now();
      if (trace) {
        trace.path = selectedPath(stats);
        if (!probeAt || now - probeAt > 3000) {
          probeAt = now;
          send(["perf-v1"]);
        }
      }
      stats.forEach((r) => {
        if (r.type !== "inbound-rtp" || r.kind !== "video") return;
        if (prev && (prev.id !== r.id || r.framesDecoded < prev.framesDecoded ||
            r.packetsReceived < prev.packetsReceived)) {
          prev = null;
          slowSince = null;
        }
        if (!prev || r.framesDecoded !== prev.framesDecoded)
          lastFrame = performance.now();
        if (prev) {
          const lost = Math.max(0, r.packetsLost - prev.packetsLost);
          const packets = r.packetsReceived - prev.packetsReceived;
          const buffered = r.jitterBufferDelay - prev.jitterBufferDelay;
          const frames =
            r.jitterBufferEmittedCount - prev.jitterBufferEmittedCount;
          const slow =
            (lost > 2 && lost > packets * 0.025) ||
            (frames > 0 && buffered / frames > 0.12) ||
            r.jitter > 0.065;
          if (trace) {
            const decoded = r.framesDecoded - prev.framesDecoded;
            trace.bufferMs = frames > 0 && buffered >= 0 ? 1000 * buffered / frames : null;
            trace.decodeMs = decoded > 0 && r.totalDecodeTime >= prev.totalDecodeTime ?
              1000 * (r.totalDecodeTime - prev.totalDecodeTime) / decoded : null;
            trace.bytes = r.bytesReceived;
          }
          slowSince = slow ? (slowSince ?? now) : null;
          if (!fast || (slow ? now - slowSince >= 450 : now - feedbackAt >= 1400)) {
            send(["quality", mode, slow]);
            feedbackAt = now;
          }
        }
        prev = r;
      });
      if (performance.now() - lastFrame > 8000) recover("画面已中断");
    } catch {
      /* ICE and channel events remain active. */
    } finally {
      sampling = false;
    }
  }, fast ? 500 : 1500);
}
function recover(reason, immediate = false) {
  if (!connectedOnce || !token) return end(reason);
  if (retries >= 6) return end("自动重连未成功，请检查电脑和网络后重试。");
  freezeView();
  cleanup();
  busy = true;
  const g = generation;
  const delay = immediate && !retries ? 0 : Math.min(8000, 700 * 2 ** retries);
  retries++;
  home("正在自动重连 · " + retries + "/6");
  function retry() {
    if (g !== generation) return;
    if (document.hidden || navigator.onLine === false) {
      home("等待网络恢复…");
      waitingRetry = retry;
      retryTimer = setTimeout(retry, 1000);
      return;
    }
    waitingRetry = null;
    startedAt = performance.now();
    attempt++;
    connect(token, g).catch(() => {
      if (g === generation) recover("连接中断");
    });
  }
  retryTimer = setTimeout(retry, delay);
}
function resumeRetry() {
  if (!waitingRetry || document.hidden || navigator.onLine === false) return;
  clearTimeout(retryTimer);
  waitingRetry();
}
window.addEventListener("online", resumeRetry);
document.addEventListener("visibilitychange", resumeRetry);
window.networkChanged = () => {
  discardStandby();
  clearTimeout(networkTimer);
  if (!connectedOnce) return;
  const g = generation;
  const before = video.getVideoPlaybackQuality?.().totalVideoFrames;
  networkTimer = setTimeout(() => {
    if (g !== generation || !pc || !dc || dc.readyState !== "open") return;
    const frames = video.getVideoPlaybackQuality?.().totalVideoFrames;
    if (navigator.onLine && pc.connectionState === "connected" &&
        frames > before && dc.bufferedAmount === 0) return;
    recover("网络已切换", true);
  }, 650);
};
window.addEventListener("offline", window.networkChanged);

function end(message) {
  connectedOnce = false;
  token = null;
  retries = 0;
  cleanup();
  thawView();
  home(message);
}
function cleanup() {
  clearTimeout(networkTimer);
  clearTimeout(retryTimer);
  waitingRetry = null;
  if (trace && trace.usable == null) trace.incomplete = true;
  trace = null;
  clearTimeout(graceTimer);
  clearInterval(statsTimer);
  pendingPoint = null;
  stopPointer();
  generation++;
  busy = false;
  clearTimeout(timeout);
  stopCamera();
  release();
  if (!connectedOnce) send(["bye"]);
  dc = null;
  pc?.close();
  broker?.end(true);
  pc = broker = null;
  video.srcObject = null;
  $("extras").hidden = $("editor").hidden = true;
}
$("leave").onclick = () => end("连接已断开");
$("forget").onclick = () => {
  if (confirm("从本机移除这台电脑？电脑端仍可单独撤销授权。")) {
    book.list = book.list.filter((x) => x.uid !== editing.uid);
    persist();
    token = null;
    home();
  }
};
async function begin(saved = null, id = null, password = null) {
  if (busy) return end("已取消");
  startedAt = performance.now();
  token = saved;
  busy = true;
  flow = crypto.randomUUID();
  attempt = 0;
  const g = ++generation;
  home(token ? "正在连接" : "将镜头对准二维码");
  try {
    if (!saved && experiment("preparePairing")) prepareSignal(true);
    if (id) {
      home("正在查找电脑…");
      const t = await directory("ticket", { name: id });
      if (g === generation) return await connect({ ...t, password }, g);
      return;
    }
    if (token) return await connect(token, g);
    $("home").hidden = true;
    $("scanner").hidden = false;
    const stream = await navigator.mediaDevices.getUserMedia({
      video: {
        facingMode: { ideal: "environment" },
        width: { ideal: 1920 },
        height: { ideal: 1080 },
      },
    });
    if (g !== generation) return stream.getTracks().forEach((t) => t.stop());
    const track = stream.getVideoTracks()[0];
    const caps = track.getCapabilities?.();
    const focus = caps?.focusMode?.includes("continuous")
      ? { focusMode: "continuous" } : {};
    if (focus.focusMode) {
      try {
        await track.applyConstraints({ advanced: [focus] });
      } catch { /* Keep the camera's native autofocus. */ }
      if (g !== generation) return stream.getTracks().forEach((t) => t.stop());
    }
    if (caps?.torch) {
      const light = $("torch");
      let on = false;
      light.hidden = false;
      light.textContent = "打开手电筒";
      light.onclick = async () => {
        try {
          await track.applyConstraints({ advanced: [focus, { torch: !on }] });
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
    while (g === generation) {
      // Decode the centre at sensor resolution without processing the entire HD frame.
      const size = Math.min(camera.videoWidth, camera.videoHeight);
      const w = Math.min(size, 960), h = w;
      if (!w) {
        await new Promise((r) => setTimeout(r, 120));
        continue;
      }
      if (canvas.width !== w) canvas.width = canvas.height = w;
      ctx.drawImage(camera, (camera.videoWidth - size) / 2,
        (camera.videoHeight - size) / 2, size, size, 0, 0, w, h);
      const qr = jsQR(ctx.getImageData(0, 0, w, h).data, w, h);
      if (qr) {
        const t = JSON.parse(qr.data);
        if (!/^[0-9a-f]{32}$/.test(t.room) || atob(t.key).length !== 32)
          throw Error();
        stopCamera();
        startedAt = performance.now();
        return await connect(t, g);
      }
      await new Promise((r) => setTimeout(r, 180));
    }
  } catch (err) {
    if (id && g === generation) return end(err.message);
    if (g === generation)
      end("无法配对，请检查相机权限、二维码和 WebView 版本。");
  }
}
const bytes = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
const encode = (b) => btoa(String.fromCharCode(...b));
async function connect(t, g) {
  if (localStorage.sessionMetrics === "1") {
    probeAt = 0;
    trace = { attempt, path: "unknown", warm: !!standby };
    samples.push(trace);
    if (samples.length > 24) samples.shift();
    mark("connect");
  }
  home(
    connectedOnce ? "正在自动重连 · " + retries + "/6" : "正在联系协调服务…",
  );
  let failure = "无法联系协调服务，请检查网络是否允许 WSS 8084 端口。";
  timeout = setTimeout(
    () => {
      if (g === generation) recover(failure);
    },
    connectedOnce ? 16000 : 35000,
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
  channel.bufferedAmountLowThreshold = 0;
  channel.onbufferedamountlow = () => {
    if (g === generation && pendingPoint) send(pendingPoint);
  };
  channel.onclose = () => {
    if (g === generation) recover($("desk").hidden ? failure : "电脑已断开");
  };
  channel.onopen = () => {
    if (g !== generation) return;
    if (!token) send(["bind"]);
    else ready();
  };
  let replacement;
  let controlReady = false,
    pictureReady = false;
  function resumeView() {
    if (!controlReady || !pictureReady || g !== generation) return;
    thawView();
    layout();
    startPointer();
  }
  function ready() {
    mark("control");
    if (pictureReady) mark("usable");
    clearTimeout(timeout);
    connectedOnce = true;
    const savedPC = book.list.find((x) => x.uid === token?.uid);
    if (savedPC) {
      savedPC.last = Date.now();
      persist();
    }
    // Only a stable connection clears the retry budget.
    setTimeout(() => {
      if (g === generation && channel.readyState === "open") retries = 0;
    }, 12000);
    const old = broker;
    broker = null;
    old?.end(true);
    chooseQuality(mode);
    watchVideo(p, g);
    send(["ready"]);
    if (recovery.open) {
      controlReady = true;
      home("正在恢复画面…");
      resumeView();
      return;
    }
    window.LocalNetwork?.landscape(true);
    $("home").hidden = true;
    $("desk").hidden = false;
    fit();
    startPointer();
  }
  channel.onmessage = (e) => {
    if (g !== generation) return;
    const [op, v, y, seq, width, height] = JSON.parse(e.data);
    if (op === "perf-v1" && trace && probeAt) {
      trace.controlRTT = Math.round(performance.now() - probeAt);
      trace.host = {};
      for (const k of ["prepare","answer","remote","resolved","grab","convert","queue","encode","frameBytes","opens","rate"])
        if (Number.isFinite(v?.[k])) trace.host[k] = v[k];
      if (["qsv","x264"].includes(v?.backend)) trace.host.backend = v.backend;
    }
    if (op === "stop") return end("电脑已主动断开");
    if (op === "position") syncPointer(v, y, seq, width, height);
    if (op === "token" && !token) {
      replacement = v;
      send(["accept", v.room]);
    }
    if (op === "saved" && replacement) {
      if ($("remember").checked && !rememberPC(replacement)) {
        end("无法安全保存授权，请检查手机存储。");
        return;
      }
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
      if (recovery.open || trace) {
        const firstFrame = () => {
          if (g !== generation) return;
          mark("frame");
          if (trace?.control != null) mark("usable");
          pictureReady = true;
          resumeView();
        };
        if (video.requestVideoFrameCallback)
          video.requestVideoFrameCallback(firstFrame);
        else video.addEventListener("loadeddata", firstFrame, { once: true });
      }
      video.play().catch(() => {});
    }
  };
  p.onconnectionstatechange = () => {
    if (g !== generation) return;
    clearTimeout(graceTimer);
    if (p.connectionState === "disconnected")
      graceTimer = setTimeout(() => {
        if (g === generation && p.connectionState === "disconnected")
          recover("连接中断");
      }, 2500);
    if (p.connectionState === "failed")
      recover($("desk").hidden ? failure : "连接中断，请重新连接。");
  };
  const topic = "palmbridge/" + t.room + "/",
    nonce = crypto.randomUUID();
  clearTimeout(expiry);
  const client = (broker =
    standby || mqtt.connect(SIGNAL, { reconnectPeriod: 0 }));
  standby = null;
  client.on("error", () => {
    if (g === generation && broker === client)
      recover("协调服务不可用，请换网重试。");
  });
  // Start gathering while the broker handshakes. Keep late public candidates.
  let published = false,
    chain = Promise.resolve();

  let answered = false;
  async function publish(fields) {
    const iv = crypto.getRandomValues(new Uint8Array(12));
    const body = JSON.stringify({
      ...fields,
      ...(fields.type === "offer" ? { parallelIce: experiment("parallelIce") && attempt === 0, model: book.me.label || window.Vault?.model?.() || "Android" } : {}),
      ...(fields.type === "offer" && !token
        ? {
            phone: { uid: book.me.uid, name: book.me.name },
            password: t.password,
            remember: $("remember").checked,
          }
        : {}),
      nonce,
      flow,
      attempt,
      time: Date.now() / 1000,
    });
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
          recover("网络地址发送失败，请重试。");
      });
  }
  let firstCandidate;
  const candidateReady = new Promise(resolve => { firstCandidate = resolve; });
  p.onicecandidate = ({ candidate: c }) => {
    if (g !== generation || broker !== client) return;
    if (c && !c.candidate) return;
    if (c && p.localDescription?.sdp.includes("a=candidate:")) firstCandidate();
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
    .then(() => {
      const deadline = new Promise(resolve => setTimeout(resolve, 180));
      return experiment("earlyOffer") ? Promise.race([candidateReady, deadline]) : deadline;
    })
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
      mark("offer");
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
        g === generation &&
        res.nonce === nonce &&
        res.type === "error" &&
        !answered
      )
        return end(res.message);
      if (
        !answered &&
        res.nonce === nonce &&
        res.type === "answer" &&
        g === generation
      ) {
        mark("answer");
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
  if (dc?.readyState === "open") {
    try {
      // Coalesce absolute moves under backpressure. Keep clicks after the final move.
      if (event[0] === "point" && dc.bufferedAmount > pointBudget) {
        pendingPoint = event;
        return;
      }
      if (pendingPoint && event[0] !== "point")
        dc.send(JSON.stringify(pendingPoint));
      pendingPoint = null;
      dc.send(JSON.stringify(event));
    } catch {
      /* closing */
    }
  }
}
