// PKG-POLISH-1 静态门禁：全仓 .vue 模板中出现的 <Re*> 自定义组件必须在同文件 <script> 中显式 import，
// 杜绝“隐身页头/隐身按钮”（模板引用未导入组件会被 Vue 静默渲染为未知元素）。
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join, resolve } from "node:path";
import { describe, expect, it } from "vitest";

const SRC_ROOT = resolve(__dirname, "../src");

function listVueFiles(dir: string): string[] {
  const out: string[] = [];
  for (const name of readdirSync(dir)) {
    const full = join(dir, name);
    const st = statSync(full);
    if (st.isDirectory()) out.push(...listVueFiles(full));
    else if (name.endsWith(".vue")) out.push(full);
  }
  return out;
}

/** 全局注册组件白名单：main.ts 中 app.component("Xxx", ...) 显式注册的名字。 */
function globalRegistrations(): Set<string> {
  const registered = new Set<string>();
  const mainTs = readFileSync(resolve(SRC_ROOT, "main.ts"), "utf-8");
  for (const m of mainTs.matchAll(/app\.component\(\s*["'](\w+)["']/g)) {
    registered.add(m[1]);
  }
  return registered;
}

/** 提取 .vue 文件 template 中使用的 Re 开头自定义组件标签（含自闭合与插槽）。 */
function templateReTags(source: string): Set<string> {
  const tags = new Set<string>();
  const templateMatch = source.match(/<template[^>]*>([\s\S]*)<\/template>\s*$/);
  const scope = templateMatch ? templateMatch[1] : source;
  for (const m of scope.matchAll(/<(Re[A-Z]\w+)/g)) tags.add(m[1]);
  return tags;
}

/** 提取 <script> 块中导入的组件名：默认导入、命名导入、花括号聚合导入（含 as 别名）。 */
function importedReIdentifiers(source: string): Set<string> {
  const ids = new Set<string>();
  for (const script of source.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)) {
    const body = script[1];
    for (const m of body.matchAll(/import\s+([A-Za-z_$][\w$]*)\s+from/g)) {
      if (m[1].startsWith("Re")) ids.add(m[1]);
    }
    for (const m of body.matchAll(/import\s*\{([^}]*)\}\s*from/g)) {
      for (const part of m[1].split(",")) {
        const seg = part.trim();
        if (!seg) continue;
        // "ReFoo as ReBar" 取别名，否则取原名
        const alias = seg.split(/\s+as\s+/);
        const name = (alias[1] || alias[0]).trim();
        if (name.startsWith("Re")) ids.add(name);
      }
    }
    // defineComponent({ components: { ReFoo } }) 本地注册兜底
    for (const m of body.matchAll(/components\s*:\s*\{([^}]*)\}/g)) {
      for (const part of m[1].split(",")) {
        const name = part.trim().split(":")[0].trim();
        if (/^Re[A-Z]\w+$/.test(name)) ids.add(name);
      }
    }
  }
  return ids;
}

describe("vueCustomComponentImportsGuard（PKG-POLISH-1 静态门禁）", () => {
  it("全仓 .vue 模板引用的 <Re*> 自定义组件均有对应 import 或全局注册", () => {
    const files = listVueFiles(SRC_ROOT);
    expect(files.length).toBeGreaterThan(50);
    const globals = globalRegistrations();
    const violations: string[] = [];
    for (const file of files) {
      const source = readFileSync(file, "utf-8");
      const used = templateReTags(source);
      if (!used.size) continue;
      const imported = importedReIdentifiers(source);
      for (const tag of used) {
        if (globals.has(tag)) continue;
        if (!imported.has(tag)) {
          violations.push(
            `${file.replace(/\\/g, "/").split("/src/")[1]}: <${tag}> 未在 <script> 中 import`
          );
        }
      }
    }
    expect(violations, `以下 Re* 组件漏导入（页头/按钮会隐身）：\n${violations.join("\n")}`).toEqual([]);
  });

  it("7 个历史漏导文件已全部补齐 import（回归锚点）", () => {
    const fixed: Array<[string, string]> = [
      ["asset/governance-workbench/index.vue", "RePageHeader"],
      ["asset/relation-review/index.vue", "RePageHeader"],
      ["asset/relation-recipes/index.vue", "RePageHeader"],
      ["asset/ai-context/index.vue", "RePageHeader"],
      ["identity/authorizations/index.vue", "RePageHeader"],
      ["ops/tools/index.vue", "RePageHeader"],
      ["asset/table-detail/index.vue", "ReEmptyState"]
    ];
    for (const [rel, tag] of fixed) {
      const source = readFileSync(join(SRC_ROOT, "views", rel), "utf-8");
      expect(importedReIdentifiers(source).has(tag), `${rel} 应 import ${tag}`).toBe(true);
      expect(templateReTags(source).has(tag), `${rel} 模板应使用 <${tag}>`).toBe(true);
    }
  });
});
