const headers = {
  "Access-Control-Allow-Origin": "https://palm.invalid",
  "Access-Control-Allow-Headers": "content-type",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
  "Cache-Control": "no-store",
};
const reply = (data, status = 200) => Response.json(data, { status, headers });
const fail = (error, status = 400) => reply({ error }, status);
const hex = (bytes) =>
  Array.from(new Uint8Array(bytes), (x) =>
    x.toString(16).padStart(2, "0"),
  ).join("");
const random = (n) => hex(crypto.getRandomValues(new Uint8Array(n)));
const hash = async (s) =>
  hex(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(s)));
const valid = (s) => typeof s === "string" && /^[0-9a-f]{64}$/.test(s);
function normalize(s) {
  if (typeof s !== "string") return null;
  const n = s.normalize("NFC").trim();
  return n && [...n].length <= 64 && !/[\p{Cc}\p{Cf}\p{Cs}]/u.test(n)
    ? n
    : null;
}
const publicDevice = "uid,name,kind,version,beat";
// Only registered PCs may submit sealed phone operations to this same directory.
async function forward(req, env, packet) {
  if (!env.BRIDGE_PRIVATE) return fail("目录未启用协助", 503);
  const { subtle } = crypto;
  const binary = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
  const base = (bytes) => btoa(String.fromCharCode(...new Uint8Array(bytes)));
  const priv = await subtle.importKey(
    "jwk",
    JSON.parse(env.BRIDGE_PRIVATE),
    { name: "RSA-OAEP", hash: "SHA-256" },
    false,
    ["unwrapKey"],
  );
  const aes = await subtle.unwrapKey(
    "raw",
    binary(packet.wrapped),
    priv,
    { name: "RSA-OAEP" },
    { name: "AES-GCM" },
    false,
    ["decrypt", "encrypt"],
  );
  const plain = await subtle.decrypt(
    { name: "AES-GCM", iv: binary(packet.iv) },
    aes,
    binary(packet.data),
  );
  const { op, body, time } = JSON.parse(new TextDecoder().decode(plain));
  if (
    !["status", "ticket", "register", "recover"].includes(op) ||
    (op === "register" && body.kind !== "phone") ||
    !Number.isFinite(time) ||
    Math.abs(Date.now() - time) > 60000
  )
    return fail("无效的协助操作", 400);
  const result = await worker.fetch(
    new Request(new URL("/" + op, req.url), {
      method: "POST",
      body: JSON.stringify(body),
      headers: {
        "cf-connecting-ip": req.headers.get("cf-connecting-ip") || "local",
      },
    }),
    env,
  );
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const response = JSON.stringify({
    status: result.status,
    body: await result.json(),
  });
  const encrypted = await subtle.encrypt(
    { name: "AES-GCM", iv },
    aes,
    new TextEncoder().encode(response),
  );
  return reply({ iv: base(iv), data: base(encrypted) });
}

const worker = {
  async fetch(req, env) {
    if (req.method === "OPTIONS") return new Response(null, { headers });
    if (
      req.method !== "POST" ||
      Number(req.headers.get("content-length")) > 16384
    )
      return fail("请求无效");
    try {
      const op = new URL(req.url).pathname.slice(1),
        b = await req.json();
      const sql = (q, ...args) => env.DB.prepare(q).bind(...args);
      const now = Math.floor(Date.now() / 1000),
        day = Math.floor(now / 86400);
      const name = normalize(b.name);
      const local = b.local === true && ["ticket", "status"].includes(op);
      if (local || ["register", "recover", "ticket"].includes(op)) {
        const key = await hash(
          op + "|" + (req.headers.get("cf-connecting-ip") || "local"),
        );
        const { count } = await sql(
          "INSERT INTO throttle VALUES(?,1,?) ON CONFLICT(key) DO UPDATE SET count=CASE WHEN period=excluded.period THEN count+1 ELSE 1 END,period=excluded.period RETURNING count",
          key,
          Math.floor(now / 60),
        ).first();
        if (count > 12) return fail("请求过于频繁，请稍后重试", 429);
        if (op !== "status" && !name) return fail("ID 无效");
      }
      if (!valid(b.secret)) return fail("身份无效", 403);
      const auth = await hash(b.secret);
      if (op === "register") {
        if (!["pc", "phone"].includes(b.kind) || !valid(b.recovery))
          return fail("登记信息不全");
        const row = await sql(
          "INSERT INTO devices(uid,name,kind,auth,recovery) VALUES(?,?,?,?,?) ON CONFLICT DO NOTHING RETURNING " +
            publicDevice,
          b.kind === "pc" && /^[0-9a-f]{32}$/.test(b.uid) ? b.uid : random(16),
          name,
          b.kind,
          auth,
          await hash(b.recovery),
        ).first();
        if (row) return reply(row);
        const existing = await sql(
          "SELECT " +
            publicDevice +
            " FROM devices WHERE name=? AND auth=? AND kind=?",
          name,
          auth,
          b.kind,
        ).first();
        return existing ? reply(existing) : fail("ID 已被使用", 409);
      }
      if (op === "recover") {
        if (!valid(b.code) || !valid(b.recovery) || b.code === b.recovery)
          return fail("恢复码无效");
        const row = await sql(
          "UPDATE devices SET auth=?,recovery=?,version=version+1 WHERE kind='phone' AND name=? AND recovery=? RETURNING " +
            publicDevice,
          auth,
          await hash(b.recovery),
          name,
          await hash(b.code),
        ).first();
        if (row) return reply(row);
        // Retrying the identical operation after a lost response never rotates again.
        const retry = await sql(
          "SELECT " +
            publicDevice +
            " FROM devices WHERE name=? AND kind='phone' AND auth=? AND recovery=?",
          name,
          auth,
          await hash(b.recovery),
        ).first();
        return retry ? reply(retry) : fail("恢复码无效或已使用", 403);
      }
      const me = local
        ? { kind: "phone", uid: "local-" + auth.slice(0, 32), version: -1 }
        : await sql(
            "SELECT " + publicDevice + " FROM devices WHERE uid=? AND auth=?",
            b.uid,
            auth,
          ).first();
      if (!me) return fail("设备身份已失效", 403);
      if (me.kind === "phone") {
        if (op === "status" && Array.isArray(b.ids) && b.ids.length <= 100) {
          if (!b.ids.length) return reply({ devices: [] });
          const rows = await sql(
            "SELECT uid,name,beat FROM devices WHERE kind='pc' AND uid IN (" +
              b.ids.map(() => "?").join(",") +
              ")",
            ...b.ids,
          ).all();
          return reply({
            devices: rows.results.map((r) => ({
              ...r,
              online: r.beat > now - 90,
            })),
          });
        }
        if (op === "ticket") {
          const host = await sql(
            "SELECT uid,name FROM devices WHERE name=? AND kind='pc' AND beat>?",
            name,
            now - 90,
          ).first();
          if (!host) return fail("电脑离线或 ID 不存在", 404);
          const id = random(16),
            key = btoa(
              String.fromCharCode(
                ...crypto.getRandomValues(new Uint8Array(32)),
              ),
            );
          await sql("DELETE FROM tickets WHERE expires<=?", now).run();
          await sql(
            "INSERT INTO tickets VALUES(?,?,?,?,?,?)",
            id,
            host.uid,
            me.uid,
            me.version,
            key,
            now + 60,
          ).run();
          return reply({ ...host, room: "join/" + host.uid + "/" + id, key });
        }
        return fail("手机 ID 不可修改", 403);
      }
      if (op === "bridge") return await forward(req, env, b.packet);
      if (op === "rename" && name) {
        const row = await sql(
          "UPDATE OR IGNORE devices SET name=? WHERE uid=? RETURNING " +
            publicDevice,
          name,
          me.uid,
        ).first();
        return row ? reply(row) : fail("ID 已被使用", 409);
      }
      if (op === "beat") {
        await sql("UPDATE devices SET beat=? WHERE uid=?", now, me.uid).run();
        const ids = Array.isArray(b.phones) ? b.phones.slice(0, 95) : [];
        const versions = ids.length
          ? (
              await sql(
                "SELECT uid,version FROM devices WHERE kind='phone' AND uid IN (" +
                  ids.map(() => "?").join(",") +
                  ")",
                ...ids,
              ).all()
            ).results
          : [];
        return reply({ ok: true, versions });
      }
      if (op === "redeem") {
        const r = await sql(
          "DELETE FROM tickets WHERE id=? AND host=? AND expires>? RETURNING *",
          b.ticket,
          me.uid,
          now,
        ).first();
        if (!r) return fail("会合已过期", 403);
        if (r.version === -1 && /^local-[a-f0-9]{32}$/.test(r.phone))
          return reply({
            phone: { uid: r.phone, name: "Android · " + r.phone.slice(-6) },
            key: r.secret,
          });
        const phone = await sql(
          "SELECT uid,name,version FROM devices WHERE uid=? AND version=?",
          r.phone,
          r.version,
        ).first();
        return phone
          ? reply({ phone, key: r.secret })
          : fail("手机已恢复", 403);
      }
      if (op === "reserve") {
        // Operator pins each account to the allowed computers and TURN keys.
        const acl = JSON.parse(env.BUDGET_ACL || "{}")[b.account];
        if (
          !acl?.hosts?.includes(me.uid) ||
          !acl.keys?.includes(b.key) ||
          !/^[0-9a-f]{32}$/.test(b.request) ||
          b.day !== day
        )
          return fail("未授权共享额度", 403);
        const amount = Number(b.amount);
        if (
          !Number.isSafeInteger(amount) ||
          amount < 1 ||
          amount > 300000000000
        )
          return fail("额度无效");
        const period = "account=? AND day>=?";
        if (
          Number.isSafeInteger(acl.carryBytes) &&
          acl.carryBytes > 0 &&
          Number.isSafeInteger(acl.carryDay) &&
          acl.carryDay <= day
        ) {
          await sql(
            "INSERT OR IGNORE INTO reservations VALUES(?,?,?,?,?)",
            b.account,
            "migration",
            "legacy",
            acl.carryDay,
            acl.carryBytes,
          ).run();
        }
        await sql(
          "INSERT OR IGNORE INTO reservations SELECT ?,?,?,?,? WHERE (SELECT coalesce(sum(amount),0) FROM days WHERE " +
            period +
            ")+?<=300000000000",
          b.account,
          b.request,
          me.uid,
          day,
          amount,
          b.account,
          day - 31,
          amount,
        ).run();
        const lease = await sql(
          "SELECT amount FROM reservations WHERE account=? AND request=? AND owner=? AND day=?",
          b.account,
          b.request,
          me.uid,
          day,
        ).first();
        const used = await sql(
          "SELECT coalesce(sum(amount),0) AS used FROM days WHERE " + period,
          b.account,
          day - 31,
        ).first();
        return lease?.amount === amount
          ? reply({ ...used, day, amount, request: b.request })
          : fail("共享额度不足", 409);
      }
      return fail("请求无效");
    } catch {
      return fail("目录暂不可用", 503);
    }
  },
};

export default worker;
