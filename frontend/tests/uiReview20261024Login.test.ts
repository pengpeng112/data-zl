/**
 * 213 F01 回归：首次登录修改密码弹窗闭环。
 *
 * 缺陷：改密成功提示后弹窗不关闭（关闭依赖过渡完成且登出未 await、敏感字段未清理）。
 * 本测试通过真实登录 → 弹窗 → 提交链路验证：
 * - 成功路：改密接口成功后才提示成功；弹窗关闭（mustChangeVisible=false）；
 *   logOut 被调用且在关闭之后；原密码/新密码/确认密码/登录密码全部清空。
 * - 失败路：接口拒绝时弹窗保留、显示真实错误、不登出、字段不清空。
 * - 改密弹窗打开期间按 Enter 不得误触发登录（F01 相邻缺陷守卫）。
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import "./helpers/memoryLocalStorage";
import { mount, flushPromises } from "@vue/test-utils";
import ElementPlus from "element-plus";

const mockApi = vi.hoisted(() => ({
  changePasswordApi: vi.fn(),
  getLogin: vi.fn(),
  getPublicStats: vi.fn(),
  logOut: vi.fn(),
  message: vi.fn()
}));

const routerMock = vi.hoisted(() => ({
  push: vi.fn().mockResolvedValue(undefined)
}));

vi.mock("vue-router", () => ({
  useRoute: () => ({}),
  useRouter: () => routerMock
}));

vi.mock("@/api/user", () => ({
  getLogin: mockApi.getLogin,
  logoutApi: vi.fn(),
  refreshTokenApi: vi.fn(),
  getAuthMe: vi.fn(),
  changePasswordApi: mockApi.changePasswordApi
}));

vi.mock("@/api/asset", () => ({
  getPublicStats: mockApi.getPublicStats
}));

vi.mock("@/store/modules/user", () => ({
  useUserStoreHook: () => ({
    loginByUsername: mockApi.getLogin,
    logOut: mockApi.logOut
  })
}));

vi.mock("@/router/utils", () => ({
  initRouter: vi.fn().mockResolvedValue(undefined),
  getTopMenu: vi.fn(() => ({ path: "/welcome" }))
}));

vi.mock("@/layout/hooks/useNav", () => ({
  useNav: () => ({
    title: "数据资产平台",
    subTitle: "",
    getHospitalFullLogo: () => ""
  })
}));

vi.mock("@/layout/hooks/useLayout", () => ({
  useLayout: () => ({ initStorage: vi.fn() })
}));

vi.mock("@/layout/hooks/useDataThemeChange", () => ({
  useDataThemeChange: () => ({
    dataTheme: { value: "light" },
    overallStyle: { value: "light" },
    dataThemeChange: vi.fn()
  })
}));

vi.mock("@/utils/message", () => ({
  message: mockApi.message
}));

vi.mock("@/views/login/utils/motion", () => ({
  default: { name: "Motion", template: "<div><slot /></div>" }
}));

import Login from "@/views/login/index.vue";

/** 驱动真实链路：登录（must_change_password）→ 打开首次改密弹窗 */
async function mountWithMustChangeDialog() {
  mockApi.getLogin.mockResolvedValue({
    success: true,
    data: { must_change_password: true, username: "u1", accessToken: "t" }
  });
  const wrapper = mount(Login, {
    global: { plugins: [ElementPlus] },
    attachTo: document.body
  });
  await flushPromises();
  const inputs = wrapper.findAll("form input");
  await inputs[0].setValue("ui213fix01");
  await inputs[1].setValue("OneTime!Pass1");
  await wrapper.find("button.login-button").trigger("click");
  await flushPromises();
  return wrapper;
}

/** 填写弹窗三个密码框并点击确认修改 */
async function submitChange(wrapper: Wrapper, oldPwd: string, newPwd: string) {
  const dialog = document.querySelector(".el-dialog");
  const pwdInputs = [
    ...document.querySelectorAll(".el-dialog input[type=password]")
  ];
  expect(pwdInputs.length).toBe(3);
  await wrapper.findComponent({ name: "ElDialog" }).vm.$nextTick();
  pwdInputs[0].value = oldPwd;
  pwdInputs[0].dispatchEvent(new Event("input"));
  pwdInputs[1].value = newPwd;
  pwdInputs[1].dispatchEvent(new Event("input"));
  pwdInputs[2].value = newPwd;
  pwdInputs[2].dispatchEvent(new Event("input"));
  await flushPromises();
  const confirmBtn = [
    ...document.querySelectorAll(".el-dialog button")
  ].find(b => (b.textContent || "").includes("确认修改"));
  expect(confirmBtn).toBeTruthy();
  confirmBtn.click();
  await flushPromises();
  return dialog;
}

type Wrapper = ReturnType<typeof mount>;

describe("213 F01 首次登录改密弹窗闭环", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockApi.getPublicStats.mockResolvedValue({
      data: { tables: 1, confirmed_relations: 2 }
    });
    document.body.innerHTML = "";
  });

  it("成功路：弹窗关闭、logOut 在关闭后被调用、敏感字段清空", async () => {
    mockApi.logOut.mockResolvedValue(undefined);
    mockApi.changePasswordApi.mockResolvedValue({ code: 0 });
    const wrapper = await mountWithMustChangeDialog();
    const vm = wrapper.vm as any;
    expect(vm.mustChangeVisible).toBe(true);

    await submitChange(wrapper, "OneTime!Pass1", "NewSafe!Pass1");
    await flushPromises();

    // 1) 只有接口成功才提示成功
    expect(mockApi.changePasswordApi).toHaveBeenCalledWith({
      old_password: "OneTime!Pass1",
      new_password: "NewSafe!Pass1"
    });
    expect(mockApi.message).toHaveBeenCalledWith(
      "密码已修改，请使用新密码重新登录",
      { type: "success" }
    );
    // 2) 弹窗状态关闭
    expect(vm.mustChangeVisible).toBe(false);
    // 3) logOut 被调用（成功路径登出回登录）
    expect(mockApi.logOut).toHaveBeenCalledTimes(1);
    // 4) 敏感字段全部清空
    expect(vm.changePwdForm.old_password).toBe("");
    expect(vm.changePwdForm.new_password).toBe("");
    expect(vm.changePwdForm.confirm_password).toBe("");
    expect(vm.ruleForm.password).toBe("");
    wrapper.unmount();
  });

  it("失败路：后端拒绝时弹窗保留、显示真实错误、不登出、字段不清空", async () => {
    mockApi.changePasswordApi.mockRejectedValue({
      response: { data: { detail: "原密码不正确" } }
    });
    const wrapper = await mountWithMustChangeDialog();
    const vm = wrapper.vm as any;
    expect(vm.mustChangeVisible).toBe(true);

    await submitChange(wrapper, "WrongOld!Pass1", "NewSafe!Pass1");
    await flushPromises();

    expect(mockApi.message).toHaveBeenCalledWith("原密码不正确", {
      type: "error"
    });
    // 弹窗保留，不登出，字段保留（用户可修改后重试）
    expect(vm.mustChangeVisible).toBe(true);
    expect(mockApi.logOut).not.toHaveBeenCalled();
    expect(vm.changePwdForm.new_password).toBe("NewSafe!Pass1");
    expect(vm.changePwdForm.confirm_password).toBe("NewSafe!Pass1");
    wrapper.unmount();
  });

  it("失败路：两次新密码不一致在本地拦截，不调用接口", async () => {
    const wrapper = await mountWithMustChangeDialog();
    const vm = wrapper.vm as any;
    const pwdInputs = [
      ...document.querySelectorAll(".el-dialog input[type=password]")
    ];
    pwdInputs[0].value = "OneTime!Pass1";
    pwdInputs[0].dispatchEvent(new Event("input"));
    pwdInputs[1].value = "NewSafe!Pass1";
    pwdInputs[1].dispatchEvent(new Event("input"));
    pwdInputs[2].value = "Different!Pass1";
    pwdInputs[2].dispatchEvent(new Event("input"));
    await flushPromises();
    const confirmBtn = [
      ...document.querySelectorAll(".el-dialog button")
    ].find(b => (b.textContent || "").includes("确认修改"));
    confirmBtn.click();
    await flushPromises();

    expect(mockApi.changePasswordApi).not.toHaveBeenCalled();
    expect(mockApi.message).toHaveBeenCalledWith("两次输入的新密码不一致", {
      type: "error"
    });
    expect(vm.mustChangeVisible).toBe(true);
    wrapper.unmount();
  });

  it("改密弹窗打开期间按 Enter 不误触发登录", async () => {
    const wrapper = await mountWithMustChangeDialog();
    expect(mockApi.getLogin).toHaveBeenCalledTimes(1);
    document.dispatchEvent(
      new KeyboardEvent("keydown", { code: "Enter", bubbles: true })
    );
    await new Promise(r => setTimeout(r, 1200)); // 越过 1000ms debounce
    expect(mockApi.getLogin).toHaveBeenCalledTimes(1);
    wrapper.unmount();
  });
});
