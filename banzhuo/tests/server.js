// 啟動真正的伺服器程式給測試用。PORT=0 由系統挑選空的埠，所以不會和其他程式衝突。
import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";

const program = fileURLToPath(new URL(`../target/debug/banzhuo${process.platform === "win32" ? ".exe" : ""}`, import.meta.url));

export async function startServer({ database = ":memory:" } = {}) {
  const child = spawn(program, { env: { ...process.env, HOST: "127.0.0.1", PORT: "0", DATABASE: database } });
  let errors = "";
  child.stderr.on("data", (data) => (errors += data));
  const url = await new Promise((resolve, reject) => {
    let output = "";
    child.stdout.on("data", (data) => {
      output += data;
      const match = output.match(/http:\/\/\S+(?=\s)/);
      if (match) resolve(match[0]);
    });
    child.on("error", reject);
    child.on("exit", (code) => reject(new Error(`伺服器沒有啟動（代碼 ${code}）：${errors}`)));
  });
  const stop = () =>
    new Promise((resolve) => {
      child.on("exit", resolve);
      child.kill();
    });
  return { url, stop };
}
