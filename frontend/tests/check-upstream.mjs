import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import test from "node:test";

test("upstream must be a single trusted origin with protected transport", () => {
  for (const [origin, allowed] of [
    ["http://127.0.0.1:8000", true], ["https://backend.example", true],
    ["http://backend.example", false], ["file:///tmp/source", false],
    ["https://token@backend.example", false], ["https://backend.example/other", false],
  ]) {
    const result = spawnSync(process.execPath, ["--input-type=module", "-e", "await import('./next.config.mjs')"], {
      env: { ...process.env, REFYN_API_ORIGIN: origin }
    });
    assert.equal(result.status === 0, allowed, origin);
  }
});
