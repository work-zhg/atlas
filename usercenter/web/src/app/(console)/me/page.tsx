"use client";

import { useLocales } from "@atlas/shell-ui";
import { errorText, PageHead, PersonAvatar } from "@atlas/ui";
import { locale } from "@atlas/web-core";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Card, Descriptions, Divider, Form, Input, Modal, Select } from "antd";
import { useMemo, useState } from "react";

import { t } from "@/i18n";
import { SetPasswordForm } from "@/components/auth/AuthCard";
import { SquareIcon } from "@/components/common";
import { api } from "@/lib/api";
import { useMe } from "@/lib/session";
import { timezoneOptions } from "@/lib/timezones";
import type { Me } from "@/lib/types";

export default function ProfilePage() {
  const { data: me } = useMe();
  const qc = useQueryClient();
  const { message } = App.useApp();
  const [pwdOpen, setPwdOpen] = useState(false);
  if (!me) return <Card loading />;

  async function save(v: { email: string; phone: string }) {
    try {
      await api.patch("/me", { email: v.email, phone: v.phone || null });
      qc.invalidateQueries({ queryKey: ["me"] });
      message.success(t("common.saved"));
    } catch (e) {
      message.error(errorText(e));
    }
  }

  return (
    <div style={{ maxWidth: 820 }}>
      <PageHead title={t("me.profile")} />
      <Card>
        <div className="uc-row" style={{ gap: 14 }}>
          <PersonAvatar name={me.user.name} size={56} />
          <div className="uc-grow">
            <span style={{ fontSize: 18, fontWeight: 650 }}>{me.user.name}</span>
            <div className="uc-muted">
              {me.user.account} · {me.tenant.name}
            </div>
          </div>
        </div>
        <Divider />
        <Descriptions column={1} size="small" styles={{ label: { width: 96 } }}>
          <Descriptions.Item label={t("common.department")}>{me.user.dept_path.join(" / ")}</Descriptions.Item>
          <Descriptions.Item label={t("user.manager")}>
            {me.manager ? (
              <span className="uc-row">
                <PersonAvatar name={me.manager.name} size={22} />
                {me.manager.name}
                <span className="uc-muted">{t("me.managerSource", { source: me.manager.source === "own_dept" ? t("user.fromOwnDept") : t("user.fromParentDept") })}</span>
              </span>
            ) : (
              "—"
            )}
          </Descriptions.Item>
        </Descriptions>
        <div className="uc-sub">{t("me.askAdmin")}</div>
        <Divider />
        <Form layout="vertical" initialValues={{ email: me.user.email, phone: me.user.phone ?? "" }} onFinish={save}>
          <div className="uc-two">
            <Form.Item name="email" label={t("common.email")} rules={[{ required: true, type: "email", message: t("user.badEmail") }]}>
              <Input />
            </Form.Item>
            <Form.Item name="phone" label={t("user.phone")} rules={[{ pattern: /^(1\d{10})?$/, message: t("user.phoneRule") }]}>
              <Input />
            </Form.Item>
          </div>
          <div style={{ textAlign: "right" }}>
            <Button type="primary" htmlType="submit">
              {t("common.save")}
            </Button>
          </div>
        </Form>
      </Card>
      <Preferences me={me} />
      <Card style={{ marginTop: 14 }}>
        <div className="uc-row" style={{ gap: 14 }}>
          <SquareIcon icon="key" size={40} />
          <div className="uc-grow">
            <b>{t("password.signInPassword")}</b>
            <div className="uc-sub">{t("password.requirement", { rules: me.password_policy })}</div>
          </div>
          <Button onClick={() => setPwdOpen(true)}>{t("password.change")}</Button>
        </div>
      </Card>
      <Modal open={pwdOpen} footer={null} onCancel={() => setPwdOpen(false)} destroyOnHidden width={440}>
        <div style={{ paddingTop: 8 }}>
          <SetPasswordForm
            me={me}
            submitText={t("password.change")}
            title={t("password.change")}
            onDone={() => {
              setPwdOpen(false);
              message.success(t("password.changed"));
            }}
          />
        </div>
      </Modal>
    </div>
  );
}

function Preferences({ me }: { me: Me }) {
  const locales = useLocales();
  const qc = useQueryClient();
  const { message } = App.useApp();
  const timezones = useMemo(() => timezoneOptions(me.user.timezone), [me.user.timezone]);

  async function save(change: { locale?: string; timezone?: string }) {
    try {
      await api.patch("/me", change);
      if (change.locale && change.locale !== locale()) return window.location.reload();
      await qc.invalidateQueries({ queryKey: ["me"] });
      message.success(t("common.saved"));
    } catch (e) {
      message.error(errorText(e));
    }
  }

  return (
    <Card style={{ marginTop: 14 }}>
      <Form layout="vertical">
        <div className="uc-two">
          {locales.length > 0 && (
            <Form.Item label={t("me.language")} extra={t("me.languageHint")}>
              <Select value={me.user.locale} options={locales.map(({ code, name }) => ({ value: code, label: name }))} onChange={(code: string) => void save({ locale: code })} />
            </Form.Item>
          )}
          <Form.Item label={t("me.timezone")} extra={t("me.timezoneHint")}>
            <Select showSearch optionFilterProp="label" value={me.user.timezone} options={timezones} onChange={(zone: string) => void save({ timezone: zone })} />
          </Form.Item>
        </div>
      </Form>
    </Card>
  );
}
