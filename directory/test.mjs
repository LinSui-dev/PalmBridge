import assert from "node:assert/strict";
import { db, env, call } from "./local.mjs";
const key = (n) => n.toString(16).padStart(64, "0");
const register = (kind, name, n) =>
  call("register", { kind, name, secret: key(n), recovery: key(n + 10) });
const both = await Promise.all([
  register("pc", "é", 1),
  register("pc", "e\u0301", 2),
]);
assert.deepEqual(both.map((x) => x.status).sort(), [200, 409]);
const pc = {
  uid: both.find((x) => x.uid).uid,
  secret: key(both[0].uid ? 1 : 2),
};
const other = { uid: (await register("pc", "B", 3)).uid, secret: key(3) };
const phone = { uid: (await register("phone", "手机", 4)).uid, secret: key(4) };
assert.equal((await call("rename", { ...pc, name: "B" })).status, 409);
assert.equal((await call("rename", { ...phone, name: "Z" })).status, 403);
await call("beat", pc);
const countPhones = () =>
  db.prepare("SELECT count(*) AS n FROM devices WHERE kind='phone'").get().n;
const before = countPhones();
const local = { local: true, secret: key(500) };
assert.equal(
  (await call("status", { ...local, ids: [pc.uid] })).devices[0].online,
  true,
);
const guest = await call("ticket", { ...local, name: "é" });
const redeem = { ...pc, ticket: guest.room.split("/").pop() };
const used = await call("redeem", redeem);
assert.match(used.phone.uid, /^local-/);
assert.equal(used.key, guest.key);
assert.equal((await call("redeem", redeem)).status, 403);
assert.equal(countPhones(), before);
const t = await call("ticket", { ...phone, name: "é" });
assert.equal(
  (await call("redeem", { ...pc, ticket: t.room.split("/").pop() })).key,
  t.key,
);
assert.equal(
  (await call("redeem", { ...pc, ticket: t.room.split("/").pop() })).status,
  403,
);
assert.equal(
  (await call("status", { ...phone, ids: [pc.uid] })).devices[0].online,
  true,
);
db.exec("UPDATE devices SET beat=1");
assert.equal(
  (await call("status", { ...phone, ids: [pc.uid] })).devices[0].online,
  false,
);
const recover = (i) =>
  call("recover", {
    name: "手机",
    code: key(14),
    secret: key(i),
    recovery: key(i + 10),
  });
assert.deepEqual(
  (await Promise.all([recover(6), recover(7)])).map((x) => x.status).sort(),
  [200, 403],
);
assert.equal((await call("status", { ...phone, ids: [] })).status, 403);
const policy = { hosts: [pc.uid, other.uid], keys: ["k"] };
env.BUDGET_ACL = JSON.stringify({
  a: policy,
  b: { ...policy, hosts: [other.uid] },
});
const reserve = (d, n, account = "a", amount = 2e11) =>
  call("reserve", {
    ...d,
    account,
    key: "k",
    request: key(n).slice(-32),
    day: Math.floor(Date.now() / 86400000),
    amount,
  });
const claims = await Promise.all([reserve(pc, 1), reserve(other, 2)]);
assert.deepEqual(claims.map((x) => x.status).sort(), [200, 409]);
assert.equal(
  (
    await reserve(
      claims[0].status === 200 ? pc : other,
      claims[0].status === 200 ? 1 : 2,
    )
  ).used,
  2e11,
);
assert.equal((await reserve(pc, 3, "b")).status, 403);
assert.equal((await reserve(other, 3, "b")).used, 2e11);
assert.equal((await reserve(pc, 4, "a", 1e11)).used, 3e11);
db.exec("UPDATE days SET day=day-32");
assert.equal((await reserve(pc, 5)).used, 2e11);
for (let i = 0; i < 13; i++) await register("pc", "B", 3);
assert.equal((await register("pc", "B", 3)).status, 429);
console.log(
  "Directory identity, tickets, recovery, rate limiting, account isolation and atomic reservations OK",
);

const versions = await call("beat", { ...pc, phones: [phone.uid] });
assert.equal(versions.versions[0].version, 2);
assert.equal((await call("rename", { ...pc, name: "电脑重命名" })).uid, pc.uid);
env.BUDGET_ACL = JSON.stringify({
  c: {
    ...policy,
    carryBytes: 150000000000,
    carryDay: Math.floor(Date.now() / 86400000),
  },
});
assert.equal((await reserve(pc, 10, "c")).status, 409);
assert.equal((await reserve(pc, 11, "c", 1000000)).used, 150001000000);
