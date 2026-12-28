import { call, env } from "./local.mjs";
import { createInterface } from "node:readline";
import { generateKeyPairSync } from "node:crypto";
const pair = generateKeyPairSync("rsa", { modulusLength: 2048 });
env.BRIDGE_PRIVATE = JSON.stringify(pair.privateKey.export({ format: "jwk" }));
const pin = {
  url: "https://directory.invalid",
  key: pair.publicKey.export({ format: "jwk" }),
};
for await (const line of createInterface({ input: process.stdin })) {
  const [op, body] = JSON.parse(line);
  console.log(JSON.stringify(op === "__pin" ? pin : await call(op, body)));
}
