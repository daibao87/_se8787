/**
 * 台灣商務表單小工具：統一編號驗證、民國日期轉換、國字大寫金額。
 *
 * @example
 * ```ts
 * import { formatAmount, formatRocDate, isValidTaxId } from "twbiz";
 *
 * isValidTaxId("22099131"); // true
 * formatRocDate("2026-12-26", "long"); // "民國115年12月26日"
 * formatAmount(12345); // "新臺幣壹萬貳仟參佰肆拾伍元整"
 * ```
 *
 * @module
 */

/** 民國日期的輸出格式。 */
export type RocStyle = "slash" | "compact" | "long";

/** 可轉換的最大金額（玖仟玖佰玖拾玖兆……）。 */
export const MAX_AMOUNT: bigint = 9_999_999_999_999_999n;

const TAX_ID_WEIGHTS = [1, 2, 1, 2, 1, 2, 4, 1];

const ISO_DATE = /^([0-9]{4})-([0-9]{2})-([0-9]{2})$/;
const OUTER_BLANKS = /^[ \t\r\n\u3000]+|[ \t\r\n\u3000]+$/g;
const ROC_LONG = /^([0-9]{1,3})年([0-9]{1,2})月([0-9]{1,2})日$/;
const ROC_SEPARATED = /^([0-9]{1,3})([/.-])([0-9]{1,2})\2([0-9]{1,2})$/;
const ROC_COMPACT = /^([0-9]{3})([0-9]{2})([0-9]{2})$/;

const DIGITS = "零壹貳參肆伍陸柒捌玖";
const PLACES: [number, string][] = [[1000, "仟"], [100, "佰"], [10, "拾"], [1, ""]];
const GROUPS: [bigint, string][] = [
  [1_000_000_000_000n, "兆"],
  [100_000_000n, "億"],
  [10_000n, "萬"],
  [1n, ""],
];

/**
 * 檢查營利事業統一編號（8 碼）的檢查碼是否正確。
 *
 * 採財政部現行規則（可被 5 整除），新舊編號都適用。只檢查格式與檢查碼，
 * 不代表該編號真的有核發。`00000000` 視為無效。
 */
export function isValidTaxId(text: string): boolean {
  if (!/^[0-9]{8}$/.test(text) || text === "00000000") return false;
  let total = 0;
  TAX_ID_WEIGHTS.forEach((weight, index) => {
    const product = Number(text[index]) * weight;
    total += Math.floor(product / 10) + (product % 10);
  });
  // 第 7 碼為 7 時，7×4=28、2+8=10，該位可取 1 或 0，兩種總和有一種整除即可。
  return total % 5 === 0 || (text[6] === "7" && (total + 1) % 5 === 0);
}

/**
 * 把 `YYYY-MM-DD` 西元日期轉成民國日期字串。
 *
 * 用字串而不用 `Date`，是為了避免時區造成差一天。`slash` 是 `115/12/26`，
 * `compact` 是補滿 7 碼的 `1151226`，`long` 是 `民國115年12月26日`。
 *
 * @throws {RangeError} 日期不存在，或早於民國元年（1912）。
 */
export function formatRocDate(isoDate: string, style: RocStyle = "slash"): string {
  const match = ISO_DATE.exec(isoDate);
  if (!match || !dateExists(Number(match[1]), Number(match[2]), Number(match[3]))) {
    throw new RangeError(`不是有效的 YYYY-MM-DD 日期：${isoDate}`);
  }
  const [, isoYear, month, day] = match;
  const year = Number(isoYear) - 1911;
  if (year < 1 || year > 999) {
    throw new RangeError(`日期超出民國 1 到 999 年：${isoDate}`);
  }
  switch (style) {
    case "slash":
      return `${year}/${month}/${day}`;
    case "compact":
      return `${pad(year, 3)}${month}${day}`;
    case "long":
      return `民國${year}年${Number(month)}月${Number(day)}日`;
    default:
      throw new RangeError(`未知的格式：${style}`);
  }
}

/**
 * 把民國日期字串轉成 `YYYY-MM-DD`。
 *
 * 接受 `115/12/26`、`115-12-26`、`115.12.26`、`1151226` 與 `115年12月26日`，
 * 前面可加「民國」或「中華民國」。
 *
 * @throws {RangeError} 格式不符，或日期不存在。
 */
export function parseRocDate(text: string): string {
  const body = text
    .replace(OUTER_BLANKS, "")
    .replace(/^(?:中華)?民國/, "")
    .replace(OUTER_BLANKS, "");

  let parts: (string | undefined)[];
  let match: RegExpExecArray | null;
  if ((match = ROC_LONG.exec(body.replace(/[ \u3000]/g, "")))) {
    parts = [match[1], match[2], match[3]];
  } else if ((match = ROC_SEPARATED.exec(body))) {
    parts = [match[1], match[3], match[4]];
  } else if ((match = ROC_COMPACT.exec(body))) {
    parts = [match[1], match[2], match[3]];
  } else {
    throw new RangeError(`無法辨識的民國日期：${text}`);
  }

  const [rocYear, month, day] = parts.map(Number) as [number, number, number];
  if (rocYear === 0) throw new RangeError(`民國沒有 0 年：${text}`);
  const year = rocYear + 1911;
  if (!dateExists(year, month, day)) throw new RangeError(`日期不存在：${text}`);
  return `${year}-${pad(month, 2)}-${pad(day, 2)}`;
}

/**
 * 把 0 到 {@link MAX_AMOUNT} 的整數轉成國字大寫。
 *
 * 超過 `Number.MAX_SAFE_INTEGER` 的金額請傳 `bigint`。
 *
 * @throws {TypeError} 不是 `number` 或 `bigint`。
 * @throws {RangeError} 不是整數、超出範圍，或 `number` 已失去精確度。
 */
export function toFinancialNumeral(amount: number | bigint): string {
  if (typeof amount !== "number" && typeof amount !== "bigint") {
    throw new TypeError(`金額必須是 number 或 bigint，收到 ${typeof amount}`);
  }
  if (typeof amount === "number" && !Number.isSafeInteger(amount)) {
    throw new RangeError(`金額必須是可精確表示的整數：${amount}`);
  }
  const value = BigInt(amount);
  if (value < 0n || value > MAX_AMOUNT) {
    throw new RangeError(`金額必須介於 0 與 ${MAX_AMOUNT} 之間：${amount}`);
  }
  if (value === 0n) return "零";

  let result = "";
  let skipped = false;
  for (const [size, unit] of GROUPS) {
    const group = Number((value / size) % 10_000n);
    if (group === 0) {
      skipped = true;
      continue;
    }
    // 中間有整組為零，或這一組不足四位時，前面要補「零」。
    if (result && (skipped || group < 1000)) result += "零";
    result += groupNumeral(group) + unit;
    skipped = false;
  }
  return result;
}

/** 把整數金額轉成可直接填入表單的寫法，例如 `新臺幣壹萬貳仟參佰肆拾伍元整`。 */
export function formatAmount(amount: number | bigint): string {
  return `新臺幣${toFinancialNumeral(amount)}元整`;
}

function groupNumeral(group: number): string {
  let result = "";
  let skipped = false;
  for (const [size, unit] of PLACES) {
    const digit = Math.floor(group / size) % 10;
    if (digit === 0) {
      skipped = true;
      continue;
    }
    if (result && skipped) result += "零";
    result += DIGITS.charAt(digit) + unit;
    skipped = false;
  }
  return result;
}

function dateExists(year: number, month: number, day: number): boolean {
  if (year < 1 || month < 1 || month > 12 || day < 1) return false;
  const leap = (year % 4 === 0 && year % 100 !== 0) || year % 400 === 0;
  const days = month === 2 ? (leap ? 29 : 28) : [4, 6, 9, 11].includes(month) ? 30 : 31;
  return day <= days;
}

function pad(value: number, width: number): string {
  return String(value).padStart(width, "0");
}
