import { DatabaseSync } from "node:sqlite";
import { readFileSync } from "node:fs";

import worker from "./worker.mjs";
const db = new DatabaseSync(":memory:");
db.exec(readFileSync(new URL("./schema.sql", import.meta.url), "utf8"));
const env = {
  DB: {
    prepare(q) {
      const s = db.prepare(q);
      return {
        bind(...args) {
          return {
            first: () => s.get(...args),
            run: () => s.run(...args),
            all: () => ({ results: s.all(...args) }),
          };
        },
      };
    },
  },
};
async function call(op, b) {
  const res = await worker.fetch(
    new Request("https://example.invalid/" + op, {
      method: "POST",
      body: JSON.stringify(b),
    }),
    env,
  );
  return { ...(await res.json()), status: res.status };
}

export { db, env, call };
