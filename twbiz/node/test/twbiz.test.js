import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import * as twbiz from "@dai8787/twbiz";

const rows = readFileSync(new URL("./vectors.tsv", import.meta.url), "utf8").trimEnd().split("\n");

function run(name, value, option) {
  try {
    switch (name) {
      case "tax_id":
        return String(twbiz.isValidTaxId(value));
      case "format_date":
        return twbiz.formatRocDate(value, option);
      case "parse_date":
        return twbiz.parseRocDate(value);
      case "numeral":
        return twbiz.toFinancialNumeral(BigInt(value));
    }
  } catch (error) {
    if (error instanceof RangeError) return "error";
    throw error;
  }
  throw new Error(`unknown function ${name}`);
}

test("shared vectors", () => {
  assert.ok(rows.length > 50);
  for (const row of rows) {
    const [name, value, option, expected] = row.split("\t");
    assert.equal(run(name, value, option), expected, row);
  }
});

test("formatAmount", () => {
  assert.equal(twbiz.formatAmount(12345), "新臺幣壹萬貳仟參佰肆拾伍元整");
  assert.equal(twbiz.formatAmount(0), "新臺幣零元整");
  assert.equal(twbiz.formatAmount(100050n), "新臺幣壹拾萬零伍拾元整");
});

test("rejects values that are not exact integers", () => {
  for (const value of [1.5, NaN, Infinity, 2 ** 53]) {
    assert.throws(() => twbiz.toFinancialNumeral(value), RangeError);
  }
  for (const value of ["100", null, undefined, true]) {
    assert.throws(() => twbiz.toFinancialNumeral(value), TypeError);
  }
});

test("rejects unknown styles", () => {
  assert.throws(() => twbiz.formatRocDate("2026-01-01", "iso"), RangeError);
});
