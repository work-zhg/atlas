"use client";

import { api, NO_WRITE, type Quota, QuotaEditor, quotasBody, quotasForm, TENANT_MODULE, useAccess } from "@atlas/ops-ui";
import { ErrorBox, FormDrawer } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";
import { useQueryClient } from "@tanstack/react-query";
import { App, Collapse, Form, Input, InputNumber, Select } from "antd";
import { useState } from "react";

import { type SetupSelection, SetupSwitches, useSetupItems } from "@/components/setup";
import { useApps, useDefaultQuotas } from "@/lib/hooks";
import type { SignupSettings } from "@/lib/types";

interface SettingsForm {
  blocked_apps: string[];
  max_users: number | null;
  valid_days: number | null;
  checks_per_ip_minute: number;
  submits_per_ip_hour: number;
  signups_per_day: number;
  reserved_codes: string[];
  terms_url: string;
}

const required = [{ required: true, message: "必填" }];
const full = { width: "100%" };

export function SettingsDrawer({ settings: s, onClose }: { settings: SignupSettings; onClose: () => void }) {
  const admin = useAccess().write(TENANT_MODULE);
  const qc = useQueryClient();
  const { message } = App.useApp();
  const [form] = Form.useForm<SettingsForm>();
  const { optional } = useApps();
  const defaults = useDefaultQuotas();
  const setupItems = useSetupItems();
  const [custom, setCustom] = useState<Record<string, Quota>>(() => quotasForm(s.plan.quotas));
  const [setup, setSetup] = useState<SetupSelection>(s.plan.setup ?? {});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function save(v: SettingsForm) {
    setBusy(true);
    setError(null);
    try {
      await api.put("/signup/settings", {
        enabled: s.enabled,
        plan: { blocked_apps: v.blocked_apps ?? [], max_users: v.max_users ?? null, valid_days: v.valid_days ?? null, quotas: quotasBody(custom), setup },
        limits: { checks_per_ip_minute: v.checks_per_ip_minute, submits_per_ip_hour: v.submits_per_ip_hour, signups_per_day: v.signups_per_day },
        reserved_codes: v.reserved_codes ?? [],
        terms_url: v.terms_url?.trim() || null,
        version: s.version,
      });
      await qc.invalidateQueries({ queryKey: ["signup-settings"] });
      message.success("已保存，对新注册的企业生效");
      onClose();
    } catch (e) {
      if (e instanceof ApiError && e.code === "VERSION_CONFLICT") {
        await qc.invalidateQueries({ queryKey: ["signup-settings"] });
        message.warning("注册设置已被其他人修改，请重新打开后编辑");
        onClose();
      } else setError(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <FormDrawer
      title="注册设置"
      width={640}
      busy={busy}
      disabled={!admin}
      hint={admin ? undefined : NO_WRITE}
      onClose={onClose}
      onSubmit={() => form.submit()}
    >
      <ErrorBox error={error} />
      <Form<SettingsForm>
        form={form}
        layout="vertical"
        disabled={!admin}
        initialValues={{
          blocked_apps: s.plan.blocked_apps,
          max_users: s.plan.max_users,
          valid_days: s.plan.valid_days,
          ...s.limits,
          reserved_codes: s.reserved_codes,
          terms_url: s.terms_url ?? "",
        }}
        onFinish={(v) => void save(v)}
      >
        <Form.Item name="blocked_apps" label="停用的应用">
          <Select
            mode={optional.length ? "multiple" : "tags"}
            allowClear
            optionFilterProp="label"
            placeholder="不选则全部可用"
            options={optional.map((a) => ({ value: a.code!, label: a.name }))}
          />
        </Form.Item>
        <div className="ops-cols-2">
          <Form.Item name="valid_days" label="试用期">
            <InputNumber min={1} max={3650} style={full} placeholder="不限" suffix="天" />
          </Form.Item>
          <Form.Item name="max_users" label="人数上限">
            <InputNumber min={1} style={full} placeholder="不限" suffix="人" />
          </Form.Item>
        </div>
        <div className="ops-cols-3">
          <Form.Item name="signups_per_day" label="每日注册上限" tooltip="填 0 时暂停注册" rules={required}>
            <InputNumber min={0} style={full} suffix="个" />
          </Form.Item>
          <Form.Item name="submits_per_ip_hour" label="单 IP 每小时注册" rules={required}>
            <InputNumber min={1} style={full} suffix="次" />
          </Form.Item>
          <Form.Item name="checks_per_ip_minute" label="单 IP 每分钟查询" tooltip="查询企业代码是否可用的次数" rules={required}>
            <InputNumber min={1} style={full} suffix="次" />
          </Form.Item>
        </div>
        <Collapse
          ghost
          items={[
            {
              key: "quota",
              label: "配额",
              forceRender: true,
              children: defaults.systems.map((sy) => (
                <QuotaEditor
                  key={sy.code}
                  system={sy}
                  defaults={defaults.data?.[sy.code]}
                  value={custom[sy.code]}
                  onChange={(v) =>
                    setCustom((c) => {
                      const next = { ...c };
                      if (v) next[sy.code] = v;
                      else delete next[sy.code];
                      return next;
                    })
                  }
                />
              )),
            },
            {
              key: "setup",
              label: "初始化内容",
              forceRender: true,
              children: (
                <>
                  <ErrorBox error={setupItems.error} />
                  {setupItems.data && (
                    <SetupSwitches items={setupItems.data.items} unavailable={setupItems.data.unavailable} value={setup} onChange={setSetup} disabled={!admin} />
                  )}
                </>
              ),
            },
            {
              key: "more",
              label: "企业代码与服务条款",
              forceRender: true,
              children: (
                <>
                  <Form.Item name="reserved_codes" label="保留的企业代码" tooltip={`系统已保留：${s.builtin_reserved_codes.join("、")}`}>
                    <Select mode="tags" tokenSeparators={[",", " ", "，"]} placeholder="输入后按回车添加" />
                  </Form.Item>
                  <Form.Item name="terms_url" label="服务条款链接" tooltip="填写后，注册时需勾选同意服务条款">
                    <Input placeholder="https://" />
                  </Form.Item>
                </>
              ),
            },
          ]}
        />
      </Form>
    </FormDrawer>
  );
}
