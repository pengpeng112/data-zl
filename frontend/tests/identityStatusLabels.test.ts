/**
 * PKG-DAY1 T3：identity 人员/账号状态枚举中文化组件测试。
 *
 * 覆盖两点：
 * 1. 纯函数：accountStatusLabel / accountStatusTagType 对已知枚举给出中文与
 *    el-tag 类型，未知值安全回退原字符串（不吞源端新枚举）；
 * 2. 组件渲染：以 persons/accounts 视图同一写法挂载 ElTag，断言 disabled 等
 *    枚举渲染为中文文本与对应颜色类（213 §6 遗留观察收口）。
 */
import { describe, expect, it } from "vitest";
import { mount } from "@vue/test-utils";
import { defineComponent, h } from "vue";
import { ElTag } from "element-plus";

import { accountStatusLabel, accountStatusTagType } from "@/views/identity/accountStatus";

// 与 persons/index.vue、accounts/index.vue 中完全相同的 el-tag 渲染写法
const AccountStatusTag = defineComponent({
  props: { status: { type: String, default: "" } },
  setup(props) {
    return () =>
      h(ElTag, { size: "small", type: accountStatusTagType(props.status) }, {
        default: () => accountStatusLabel(props.status)
      });
  }
});

describe("accountStatus 纯函数", () => {
  it("已知枚举映射为中文标签", () => {
    expect(accountStatusLabel("active")).toBe("启用");
    expect(accountStatusLabel("enabled")).toBe("启用");
    expect(accountStatusLabel("disabled")).toBe("已停用");
    expect(accountStatusLabel("inactive")).toBe("停用");
    expect(accountStatusLabel("locked")).toBe("已锁定");
    expect(accountStatusLabel("retired")).toBe("已注销");
    expect(accountStatusLabel("unknown")).toBe("未标注");
  });

  it("未知值安全回退原字符串，空值回退占位符", () => {
    expect(accountStatusLabel("frozen_v2")).toBe("frozen_v2");
    expect(accountStatusLabel("")).toBe("-");
    expect(accountStatusLabel(null)).toBe("-");
    expect(accountStatusLabel(undefined)).toBe("-");
  });

  it("el-tag 类型映射与任务口径一致（active=success、disabled=danger、locked=warning）", () => {
    expect(accountStatusTagType("active")).toBe("success");
    expect(accountStatusTagType("disabled")).toBe("danger");
    expect(accountStatusTagType("locked")).toBe("warning");
    expect(accountStatusTagType("inactive")).toBe("info");
    expect(accountStatusTagType("whatever-new")).toBe("info");
  });
});

describe("accountStatus 组件渲染", () => {
  const mountTag = (status: string) => mount(AccountStatusTag, { props: { status } });

  it.each([
    ["disabled", "已停用", "el-tag--danger"],
    ["active", "启用", "el-tag--success"],
    ["locked", "已锁定", "el-tag--warning"],
    ["retired", "已注销", "el-tag--info"]
  ])("%s 渲染为中文标签「%s」且带 %s 颜色类", (status, label, colorClass) => {
    const wrapper = mountTag(status);
    const tag = wrapper.find(".el-tag");
    expect(tag.exists()).toBe(true);
    expect(tag.text()).toBe(label);
    expect(tag.classes()).toContain(colorClass);
  });

  it("未知枚举渲染为原字符串且不抛错", () => {
    const wrapper = mountTag("frozen_v2");
    expect(wrapper.find(".el-tag").text()).toBe("frozen_v2");
  });
});
