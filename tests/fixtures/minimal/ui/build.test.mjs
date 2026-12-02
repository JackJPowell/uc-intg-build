import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

test("fixture has the expected bundled content", async () => {
  assert.match(await readFile("index.html", "utf8"), /UC build fixture/);
});
