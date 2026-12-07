// Executable frontend architecture & compatibility guards replacing prose in frontend/AGENTS.md.
import { readdirSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

const FRONTEND_ROOT = resolve(__dirname, "..");

describe("frontend architecture guards", () => {
  it("every router module under src/router/modules/*.ts exports a default object", () => {
    const modulesDir = resolve(FRONTEND_ROOT, "src/router/modules");
    const files = readdirSync(modulesDir).filter(f => f.endsWith(".ts"));
    expect(files.length).toBeGreaterThanOrEqual(10);
    for (const file of files) {
      const text = readFileSync(resolve(modulesDir, file), "utf-8");
      expect(text, `${file} missing export default`).toMatch(/\bexport\s+default\b/);
    }
  });

  it("preserves legacy /relations/{id}/review and /dict-medical/* API client contracts", () => {
    const assetApi = readFileSync(resolve(FRONTEND_ROOT, "src/api/asset.ts"), "utf-8");
    const dictApi = readFileSync(resolve(FRONTEND_ROOT, "src/api/dict.ts"), "utf-8");
    expect(assetApi).toMatch(/\/api\/v1\/relations\/\$\{id\}\/review/);
    expect(dictApi).toMatch(/\/api\/v1\/dict-medical\//);
  });

  it("keeps frontend root free of leftover *.log artifacts", () => {
    const logs = readdirSync(FRONTEND_ROOT).filter(name => name.endsWith(".log"));
    expect(logs).toEqual([]);
  });
});
