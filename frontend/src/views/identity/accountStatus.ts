// 213 §6 遗留观察收口（PKG-DAY1 T3）：identity 人员/账号视图的账号状态列
// 此前直接显示源端原始枚举（disabled/active/locked/…）。统一中文标签与
// el-tag 颜色映射；未知值安全回退原字符串，不吞源端新枚举。
// 值域依据：backend/app/services/his_identity_sync.py 与
// identity_source_collector.py 的 normalizer 输出（active/inactive/disabled/
// unknown）+ JHEMR/CDMS 源（locked/retired/enabled）。
const ACCOUNT_STATUS_LABELS: Record<string, string> = {
  active: "启用",
  enabled: "启用",
  inactive: "停用",
  disabled: "已停用",
  locked: "已锁定",
  retired: "已注销",
  unknown: "未标注"
};

const ACCOUNT_STATUS_TAG_TYPES: Record<string, "success" | "warning" | "danger" | "info"> = {
  active: "success",
  enabled: "success",
  inactive: "info",
  disabled: "danger",
  locked: "warning",
  retired: "info",
  unknown: "info"
};

export function accountStatusLabel(value?: string | null): string {
  const raw = String(value ?? "").trim();
  if (!raw) return "-";
  return ACCOUNT_STATUS_LABELS[raw.toLowerCase()] || raw;
}

export function accountStatusTagType(value?: string | null): "success" | "warning" | "danger" | "info" {
  const raw = String(value ?? "").trim().toLowerCase();
  return ACCOUNT_STATUS_TAG_TYPES[raw] || "info";
}
