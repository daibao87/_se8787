// 用 wrangler dev 在本機啟動和線上相同的執行環境（workerd）。資料放在暫存資料夾。
import { spawn } from "node:child_process";
import { mkdtemp, rm } from "node:fs/promises";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("..", import.meta.url));

function freePort() {
  return new Promise((resolve) => {
    const server = createServer().listen(0, "127.0.0.1", () => {
      const { port } = server.address();
      server.close(() => resolve(port));
    });
  });
}

export async function startServer() {
  const folder = await mkdtemp(join(tmpdir(), "raise-hand-"));
  const [port, inspector] = [await freePort(), await freePort()];
  const wrangler = join(root, "node_modules/wrangler/bin/wrangler.js");
  const child = spawn(
    process.execPath,
    [wrangler, "dev", "--ip", "127.0.0.1", "--port", port, "--inspector-port", inspector, "--persist-to", folder, "--show-interactive-dev-session=false"],
    { cwd: root, env: { ...process.env, WRANGLER_SEND_METRICS: "false", CI: "1" } },
  );
  let output = "";
  child.stdout.on("data", (data) => (output += data));
  child.stderr.on("data", (data) => (output += data));
  const url = `http://127.0.0.1:${port}`;
  const stop = async () => {
    const closed = new Promise((resolve) => child.on("exit", resolve));
    child.kill();
    await closed;
    await rm(folder, { recursive: true, force: true, maxRetries: 5 });
  };
  for (let i = 0; i < 120; i += 1) {
    if (child.exitCode !== null) break;
    const ready = await fetch(`${url}/api/rooms`).then((response) => response.status === 405, () => false);
    if (ready) return { url, stop };
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  child.kill();
  throw new Error(`wrangler dev 沒有啟動：\n${output}`);
}
