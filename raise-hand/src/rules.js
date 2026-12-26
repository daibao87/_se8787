// 輸入檢查。不依賴 Cloudflare 的功能，所以可以直接用 Node.js 測試。

export class RuleError extends Error {}

export function text(value, label, limit) {
  if (typeof value !== "string") throw new RuleError(`${label}的格式不正確`);
  const clean = value.replace(/\s+/g, " ").trim();
  if (!clean) throw new RuleError(`請填寫${label}`);
  if ([...clean].length > limit) throw new RuleError(`${label}最多 ${limit} 個字`);
  return clean;
}

export function options(values) {
  if (!Array.isArray(values)) throw new RuleError("選項的格式不正確");
  const clean = values.filter((value) => value !== "").map((value) => text(value, "選項", 40));
  if (clean.length < 2) throw new RuleError("至少要有 2 個選項");
  if (clean.length > 6) throw new RuleError("最多 6 個選項");
  if (new Set(clean).size !== clean.length) throw new RuleError("選項不能重複");
  return clean;
}

export const isCode = (value) => /^[1-9][0-9]{5}$/.test(value);
export const isVoter = (value) => typeof value === "string" && /^[0-9a-f]{32}$/.test(value);

/** 6 位數房間代碼，開頭不為 0，方便口頭唸出來。 */
export function randomCode() {
  // 捨棄最後不足 900000 的區段，每個代碼的機率才會相同
  const limit = Math.floor(2 ** 32 / 900000) * 900000;
  const box = new Uint32Array(1);
  do crypto.getRandomValues(box);
  while (box[0] >= limit);
  return String(100000 + (box[0] % 900000));
}

export function randomKey() {
  return [...crypto.getRandomValues(new Uint8Array(16))].map((byte) => byte.toString(16).padStart(2, "0")).join("");
}

export async function digest(value) {
  const hash = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value));
  return [...new Uint8Array(hash)].map((byte) => byte.toString(16).padStart(2, "0")).join("");
}
