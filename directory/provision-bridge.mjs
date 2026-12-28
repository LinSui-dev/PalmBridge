import { generateKeyPairSync } from "node:crypto";
import { spawnSync } from "node:child_process";
import { existsSync, mkdirSync, writeFileSync } from "node:fs";
const url = new URL(process.argv[2]);
if (url.protocol !== "https:" || url.origin !== process.argv[2])
  throw Error("Expected HTTPS origin");
const dir = new URL("../android/app/src/main/assets/vendor/", import.meta.url);
mkdirSync(dir, { recursive: true });
const file = new URL("directory-pin.json", dir);
function run(args, input) {
  const r = spawnSync(
    process.execPath,
    [process.env.WRANGLER_JS, ...args, "--config", "wrangler.local.toml"],
    { input, encoding: "utf8", cwd: new URL(".", import.meta.url) },
  );
  if (r.status !== 0) throw Error("Wrangler failed");
  return r.stdout;
}
if (
  existsSync(file) ||
  JSON.parse(run(["secret", "list"])).some((s) => s.name === "BRIDGE_PRIVATE")
)
  throw Error("Bridge already provisioned");
const pair = generateKeyPairSync("rsa", { modulusLength: 2048 });
run(
  ["secret", "put", "BRIDGE_PRIVATE"],
  JSON.stringify(pair.privateKey.export({ format: "jwk" })),
);
writeFileSync(
  file,
  JSON.stringify({
    url: url.origin,
    key: pair.publicKey.export({ format: "jwk" }),
  }),
  { flag: "wx" },
);
console.log("Public pin created");
