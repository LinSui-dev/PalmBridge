import { call } from "./local.mjs";
import { createInterface } from "node:readline";
for await (const line of createInterface({ input: process.stdin })) {
  const [op, body] = JSON.parse(line);
  console.log(JSON.stringify(await call(op, body)));
}
