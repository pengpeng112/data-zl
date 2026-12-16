/**
 * 227 阶段A（DEF-225-T2-01）：顶栏 lay-notice 通知铃权限预判回归。
 *
 * 无 quality.notification.read 权限的账号挂载时不发起通知请求（0 次调用，
 * 消除每页 1 条 403 控制台噪音）；有权限/管理员角色挂载时恰好请求 1 次。
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { mount } from "@vue/test-utils";
import ElementPlus from "element-plus";

const mockApi = vi.hoisted(() => ({
  listQualityNotifications: vi.fn()
}));

vi.mock("@/api/quality", () => ({
  listQualityNotifications: mockApi.listQualityNotifications
}));

vi.mock("vue-router", () => ({
  useRoute: () => ({ fullPath: "/", query: {} })
}));

// NoticeItem.vue 引用 @/layout/hooks/useNav 会级联拉起 @/router 完整路由表；
// 测试仅需 tooltipEffect，与 lay-notice 顶栏场景一致地隔离路由依赖。
vi.mock("@/layout/hooks/useNav", () => ({
  useNav: () => ({ tooltipEffect: "dark" })
}));

import LayNotice from "@/layout/components/lay-notice/index.vue";

const USER_KEY = "user-info";

function setProfile(profile: Record<string, unknown> | null) {
  if (profile === null) {
    localStorage.removeItem(USER_KEY);
  } else {
    localStorage.setItem(USER_KEY, JSON.stringify(profile));
  }
}

async function mountNotice() {
  const wrapper = mount(LayNotice, {
    global: { plugins: [ElementPlus] }
  });
  await new Promise(resolve => setTimeout(resolve, 0));
  return wrapper;
}

describe("lay-notice permission gate (227 阶段A)", () => {
  beforeEach(() => {
    mockApi.listQualityNotifications.mockReset();
    mockApi.listQualityNotifications.mockResolvedValue({ items: [], unread: 0 });
    localStorage.clear();
  });

  it("skips listQualityNotifications without quality.notification.read", async () => {
    setProfile({ roles: ["editor"], permissions: ["asset.overview.view"] });
    const wrapper = await mountNotice();
    expect(mockApi.listQualityNotifications).not.toHaveBeenCalled();
    wrapper.unmount();
  });

  it("skips the request when no stored profile exists", async () => {
    setProfile(null);
    const wrapper = await mountNotice();
    expect(mockApi.listQualityNotifications).not.toHaveBeenCalled();
    wrapper.unmount();
  });

  it("calls listQualityNotifications once for granted profiles", async () => {
    setProfile({ roles: [], permissions: ["quality.notification.read"] });
    const wrapper = await mountNotice();
    expect(mockApi.listQualityNotifications).toHaveBeenCalledTimes(1);
    wrapper.unmount();
  });

  it("platform_admin role passes the gate", async () => {
    setProfile({ roles: ["platform_admin"], permissions: [] });
    const wrapper = await mountNotice();
    expect(mockApi.listQualityNotifications).toHaveBeenCalledTimes(1);
    wrapper.unmount();
  });
});
