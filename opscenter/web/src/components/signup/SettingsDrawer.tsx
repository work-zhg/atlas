"use client";

import { api, NO_WRITE, type Quota, QuotaEditor, quotasBody, quotasForm, TENANT_MODULE, useAccess } from "@atlas/ops-ui";
import { ErrorBox, FormDrawer } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";
import { useQueryClient } from "@tanstack/react-query";
import { App, Collapse, Form, Input, InputNumber, Select } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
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

const required = [{ required: true, message: t("common.required") }];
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
      message.success(t("signup.saved"));
      onClose();
    } catch (e) {
      if (e instanceof ApiError && e.code === "VERSION_CONFLICT") {
        await qc.invalidateQueries({ queryKey: ["signup-settings"] });
        message.warning(t("signup.conflictReopen"));
        onClose();
      } else setError(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <FormDrawer
      title={t("signup.settings")}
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
        <Form.Item name="blocked_apps" label={t("open.disabledApps")}>
          <Select
            mode={optional.length ? "multiple" : "tags"}
            allowClear
            optionFilterProp="label"
            placeholder={t("open.allApps")}
            options={optional.map((a) => ({ value: a.code!, label: a.name }))}
          />
        </Form.Item>
        <div className="ops-cols-2">
          <Form.Item name="valid_days" label={t("signup.trial")}>
            <InputNumber min={1} max={3650} style={full} placeholder={t("common.unlimited")} suffix={t("unit.days")} />
          </Form.Item>
          <Form.Item name="max_users" label={t("open.seats")}>
            <InputNumber min={1} style={full} placeholder={t("common.unlimited")} suffix={t("unit.people")} />
          </Form.Item>
        </div>
        <div className="ops-cols-3">
          <Form.Item name="signups_per_day" label={t("signup.dailyLimit")} tooltip={t("signup.zeroPauses")} rules={required}>
            <InputNumber min={0} style={full} suffix={t("unit.items")} />
          </Form.Item>
          <Form.Item name="submits_per_ip_hour" label={t("signup.ipHourly")} rules={required}>
            <InputNumber min={1} style={full} suffix={t("unit.times")} />
          </Form.Item>
          <Form.Item name="checks_per_ip_minute" label={t("signup.ipLookups")} tooltip={t("signup.lookupNote")} rules={required}>
            <InputNumber min={1} style={full} suffix={t("unit.times")} />
          </Form.Item>
        </div>
        <Collapse
          ghost
          items={[
            {
              key: "quota",
              label: t("tenant.quota"),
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
              label: t("open.setup"),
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
              label: t("signup.codesAndTerms"),
              forceRender: true,
              children: (
                <>
                  <Form.Item name="reserved_codes" label={t("signup.reserved")} tooltip={t("signup.builtInReserved", { codes: s.builtin_reserved_codes.join(t("common.listSeparator")) })}>
                    <Select mode="tags" tokenSeparators={[",", " ", t("models.join")]} placeholder={t("signup.enterToAdd")} />
                  </Form.Item>
                  <Form.Item name="terms_url" label={t("signup.termsUrl")} tooltip={t("signup.termsNote")}>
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
