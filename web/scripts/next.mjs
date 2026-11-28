import { spawn } from "node:child_process";
import { createRequire } from "node:module";

process.env.NEXT_TELEMETRY_DISABLED = "1";

const require = createRequire(import.meta.url);
const nextBin = require.resolve("next/dist/bin/next");
const args = process.argv.slice(2);

const child = spawn(process.execPath, [nextBin, ...args], {
  stdio: "inherit",
  env: { ...process.env, NEXT_TELEMETRY_DISABLED: "1" },
});

child.on("exit", (code) => {
  process.exit(code ?? 0);
});
