/**
 * 213 F04 回归：用户可见字符串治理。
 *
 * 规则（WP3）：模板与返回前端的显示名不得出现内部测试编号（QA ST-、B0x、
 * 括注计划编号）；代码注释中的历史编号不算缺陷。权限资源码、查询编码、
 * 运行 ID 作为数据列/定位标识允许保留。
 */
import { describe, expect, it } from "vitest";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { resolve, join } from "node:path";

const FRONTEND_ROOT = resolve(__dirname, "../src");
const BACKEND_PERMS = resolve(__dirname, "../../backend/app/api/v1/permissions.py");

/** 递归收集 .vue 文件 */
function collectVueFiles(dir: string): string[] {
  const out: string[] = [];
  for (const name of readdirSync(dir)) {
    const full = join(dir, name);
    const st = statSync(full);
    if (st.isDirectory()) out.push(...collectVueFiles(full));
    else if (name.endsWith(".vue")) out.push(full);
  }
  return out;
}

/** 取 <script> 之后的模板部分（含 <style>，样式名同样用户可见性低但保守纳入） */
function templatePart(src: string): string {
  const idx = src.indexOf("</script>");
  return idx === -1 ? src : src.slice(idx);
}

const BANNED = [
  /QA ST-/,
  /\bB0[0-9]\b/,
  /（\d{2,3} [^）]*(批次|阶段|P0|P1|P2)/ // 括注内部计划编号形态，如（186 v1.10 P0-11…
];

describe("213 F04 用户可见字符串检查", () => {
  it("视图/布局模板不得出现内部测试编号", () => {
    const files = [
      ...collectVueFiles(join(FRONTEND_ROOT, "views")),
      ...collectVueFiles(join(FRONTEND_ROOT, "layout"))
    ];
    expect(files.length).toBeGreaterThan(50);
    const offenders: string[] = [];
    for (const f of files) {
      const tpl = templatePart(readFileSync(f, "utf-8"));
      for (const re of BANNED) {
        const m = tpl.match(re);
        if (m) offenders.push(`${f}: ${m[0]}`);
      }
    }
    expect(offenders, offenders.join("\n")).toEqual([]);
  });

  it("权限目录 name_cn 显示名不含内部测试编号或默认角色注释", () => {
    const src = readFileSync(BACKEND_PERMS, "utf-8");
    const nameCnList = [...src.matchAll(/"name_cn":\s*"([^"]+)"/g)].map(m => m[1]);
    expect(nameCnList.length).toBeGreaterThan(100);
    const offenders = nameCnList.filter(
      n => /QA ST-/.test(n) || /\bB0[0-9]\b/.test(n) || n.includes("默认仅")
    );
    expect(offenders, offenders.join("\n")).toEqual([]);
  });

  it("本轮指定文案替换已生效（数据集表单/调度副标题/系统图/查询导出）", () => {
    const catalog = readFileSync(
      resolve(__dirname, "../src/views/datasets/catalog/index.vue"),
      "utf-8"
    );
    expect(catalog).toContain("提交分类提案（数据集版本，支持并发校验）");
    expect(catalog).toContain("数据集编码");
    expect(catalog).toContain("版本 ID");
    expect(catalog).toContain("期望版本号（并发校验）");
    expect(catalog).toContain("提交提案（对象键自动拼接）");
    expect(catalog).not.toContain("dataset_version，CAS 并发控制");
    const scheduler = readFileSync(
      resolve(__dirname, "../src/views/ops/scheduler-board/index.vue"),
      "utf-8"
    );
    expect(scheduler).toContain("本页仅用于查看；启停操作请使用原有管理入口");
    expect(scheduler).not.toContain("任务启停请走既有端点");
    const systemMap = readFileSync(
      resolve(__dirname, "../src/views/asset/system-map/index.vue"),
      "utf-8"
    );
    expect(systemMap).toContain("力导向可视化");
    expect(systemMap).not.toContain("force 直观视图");
    const queries = readFileSync(
      resolve(__dirname, "../src/views/query-center/queries/index.vue"),
      "utf-8"
    );
    expect(queries).toContain("导出 CSV（含运行溯源）");
  });
});
