// 209 S0.7: 前端路由盘点——读 src/router/modules/*.ts 文本，正则抽取 path/name/title/showLink。
// 方法说明：正则抽取（非 TS AST），动态路由若有会漏，另以 plan186Menus vitest 结果交叉核对。
import fs from "node:fs";
import path from "node:path";

const dir = path.resolve(process.argv[2], "src/router/modules");
const files = fs.readdirSync(dir).filter((f) => f.endsWith(".ts"));
const routes = [];
for (const f of files) {
  const text = fs.readFileSync(path.join(dir, f), "utf8");
  // 逐 route 对象块抓取：以 { path: 为锚做宽松切块
  const blocks = text.split(/\n(?=\s*\{\s*path:)/g);
  for (const b of blocks) {
    const pm = b.match(/path:\s*["'`]([^"'`]+)["'`]/);
    if (!pm) continue;
    const nm = b.match(/name:\s*["'`]([^"'`]+)["'`]/);
    const tm = b.match(/title:\s*["'`]([^"'`]+)["'`]/);
    const sl = b.match(/showLink:\s*(true|false)/);
    const rank = b.match(/rank:\s*(\w+|\d+)/);
    routes.push({
      module: f,
      path: pm[1],
      name: nm ? nm[1] : "",
      title: tm ? tm[1] : "",
      showLink: sl ? sl[1] : "",
      rank: rank ? rank[1] : "",
    });
  }
}
// path/name 唯一性
const dupPaths = {}, dupNames = {};
for (const r of routes) {
  (dupPaths[r.path] ||= []).push(r.module);
  if (r.name) (dupNames[r.name] ||= []).push(r.module);
}
const dupPathKeys = Object.entries(dupPaths).filter(([, v]) => v.length > 1).map(([k, v]) => [k, v.length]);
const dupNameKeys = Object.entries(dupNames).filter(([, v]) => v.length > 1).map(([k, v]) => [k, v.length]);
const out = {
  method: "regex-extraction over src/router/modules/*.ts",
  module_file_count: files.length,
  route_object_count: routes.length,
  path_count: new Set(routes.map((r) => r.path)).size,
  duplicate_paths: Object.fromEntries(dupPathKeys),
  duplicate_names: Object.fromEntries(dupNameKeys),
  routes,
};
console.log(JSON.stringify(out, null, 1));
