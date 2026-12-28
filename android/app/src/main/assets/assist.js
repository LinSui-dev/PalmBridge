// A phone request stays sealed to the directory even when a paired PC forwards it.
async function assistPacket(url, op, body) {
  const pin = await (await fetch("vendor/directory-pin.json")).json();
  if (pin.url !== url) throw Error("目录地址与预置公钥不匹配");
  const wc = crypto.subtle;
  const key = await wc.importKey(
    "jwk",
    pin.key,
    { name: "RSA-OAEP", hash: "SHA-256" },
    false,
    ["wrapKey"],
  );
  const aes = await wc.generateKey({ name: "AES-GCM", length: 256 }, true, [
    "encrypt",
    "decrypt",
  ]);
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const raw = new TextEncoder().encode(
    JSON.stringify({ op, body, time: Date.now() }),
  );
  const data = await wc.encrypt({ name: "AES-GCM", iv }, aes, raw);
  const wrapped = await wc.wrapKey("raw", aes, key, { name: "RSA-OAEP" });
  return {
    packet: {
      iv: encode(iv),
      data: encode(new Uint8Array(data)),
      wrapped: encode(new Uint8Array(wrapped)),
    },
    async open(result) {
      const plain = await wc.decrypt(
        { name: "AES-GCM", iv: bytes(result.iv) },
        aes,
        bytes(result.data),
      );
      const response = JSON.parse(new TextDecoder().decode(plain));
      if (!Number.isInteger(response.status)) throw Error("无效响应");
      return response;
    },
  };
}

async function sendAssisted(pc, envelope) {
  const codec = await crypto.subtle.importKey(
    "raw",
    bytes(pc.key),
    "AES-GCM",
    false,
    ["encrypt", "decrypt"],
  );
  const nonce = crypto.randomUUID(),
    topic = "palmbridge/" + pc.room + "/";
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const raw = new TextEncoder().encode(
    JSON.stringify({
      type: "assist",
      nonce,
      time: Date.now() / 1000,
      packet: envelope.packet,
    }),
  );
  const cipher = await crypto.subtle.encrypt(
    { name: "AES-GCM", iv },
    codec,
    raw,
  );
  return new Promise((resolve, reject) => {
    const client = mqtt.connect(SIGNAL, {
      reconnectPeriod: 0,
      connectTimeout: 6000,
    });
    let done = false;
    const timer = setTimeout(() => finish(), 9500);
    function finish(value) {
      if (done) return;
      done = true;
      clearTimeout(timer);
      client.end(true);
      if (value) resolve(value);
      else reject(Error("协助电脑未响应"));
    }
    client.on("error", () => finish());
    client.once("close", () => finish());
    client.once("connect", () =>
      client.subscribe(topic + "answer", { qos: 1 }, (err) => {
        if (err) return finish();
        if (!done)
          client.publish(
            topic + "offer",
            encode([...iv, ...new Uint8Array(cipher)]),
            { qos: 1 },
          );
      }),
    );
    client.on("message", async (_, msg) => {
      if (done || msg.length > 100000) return;
      try {
        const block = bytes(msg.toString());
        const plain = await crypto.subtle.decrypt(
          { name: "AES-GCM", iv: block.slice(0, 12) },
          codec,
          block.slice(12),
        );
        const r = JSON.parse(new TextDecoder().decode(plain));
        if (r.type === "assisted" && r.nonce === nonce)
          finish(r.result ? await envelope.open(r.result) : null);
      } catch {
        /* ignore unrelated signal data */
      }
    });
  });
}

let assistFirstUntil = 0;
async function viaComputer(url, op, body, qr) {
  const candidates = qr
    ? [qr]
    : [...book.list].sort((a, b) => b.last - a.last).slice(0, 3);
  if (!candidates.length)
    throw Error("目录不可达。请用电脑协助扫码或从首页扫码绑定。");
  const env = await assistPacket(url, op, body);
  // Retry a lone helper once with the same identity if the reply was lost.
  if (candidates.length === 1) candidates.push(candidates[0]);
  let result;
  for (const pc of candidates) {
    try {
      result = await sendAssisted(pc, env);
      break;
    } catch {}
  }
  if (!result) throw Error("没有在线的协助电脑");
  assistFirstUntil = Date.now() + 90000;
  return result;
}
