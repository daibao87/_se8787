import assert from "node:assert/strict";
import { test } from "node:test";
import { digest, isCode, isVoter, options, randomCode, randomKey, RuleError, text } from "../src/rules.js";

test("文字會去掉多餘空白，並以字數計算長度", () => {
  assert.equal(text("  期中考\n 範圍 ", "問題", 6), "期中考 範圍");
  assert.throws(() => text("   ", "問題", 6), /請填寫問題/);
  assert.throws(() => text("一二三", "問題", 2), /最多 2 個字/);
  assert.equal(text("👍👍", "問題", 2), "👍👍");
  assert.throws(() => text(123, "問題", 2), RuleError);
});

test("投票選項規則", () => {
  assert.deepEqual(options([" 懂 ", "不懂", ""]), ["懂", "不懂"]);
  assert.throws(() => options(["懂"]), /至少/);
  assert.throws(() => options(["懂", "懂 "]), /重複/);
  assert.throws(() => options([..."1234567"]), /最多/);
  assert.throws(() => options("懂"), RuleError);
});

test("代碼與金鑰格式", async () => {
  const codes = Array.from({ length: 1000 }, randomCode);
  assert.ok(codes.every(isCode));
  assert.ok(new Set(codes).size > 950);
  assert.ok(!isCode("012345") && !isCode("1234567") && !isCode("12345a"));
  assert.ok(isVoter(randomKey()) && !isVoter("x") && !isVoter(null));
  assert.equal(await digest("abc"), "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
});
