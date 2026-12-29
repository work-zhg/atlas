"use client";

import { errorText } from "@atlas/ui";
import { useMutation } from "@tanstack/react-query";
import { Alert, App, Form, Modal, Select } from "antd";
import { useEffect } from "react";

import { t } from "@/i18n";
import { api } from "@/lib/api";
import { daysLater } from "@/lib/format";
import { can, cannotReason } from "@/lib/session";
import type { Instance, Role } from "@/lib/types";

import { Hint } from "./common";
import { SubjectSelect } from "./PickMemberModal";

interface Values {
  subjects: string[];
  role: string;
  expiry: string;
}

const EXPIRY = [
  { value: "", label: t("member.neverExpires") },
  { value: "30", label: t("expiry.days30") },
  { value: "90", label: t("expiry.days90") },
  { value: "180", label: t("expiry.halfYear") },
];

export function AddMembersModal({
  open,
  instance,
  kind,
  id,
  roles,
  existing,
  onClose,
  onAdded,
}: {
  open: boolean;
  instance: Instance;
  kind: "projects" | "groups";
  id: string;
  roles: Role[];
  existing: Set<string>;
  onClose: () => void;
  onAdded: () => void;
}) {
  const [form] = Form.useForm<Values>();
  const { message } = App.useApp();
  const preferred = roles.find((r) => r.key === "developer" || r.key === "write") ?? roles[roles.length - 1];

  useEffect(() => {
    if (open) form.setFieldsValue({ subjects: [], role: preferred?.key, expiry: "" });
  }, [open, form, preferred?.key]);

  const add = useMutation({
    mutationFn: async () => {
      const v = await form.validateFields();
      return api.post(`/instances/${instance.instance_uuid}/${kind}/${id}/members`, {
        subjects: v.subjects,
        role: v.role,
        expires_on: v.expiry ? daysLater(Number(v.expiry)) : null,
      });
    },
    onSuccess: (results) => {
      const created = results.filter((r) => r.created_account).map((r) => `@${r.username}`);
      message.success(
        t("member.addedCount", { count: results.length, more: created.length ? t("member.createdAccounts", { names: created.join(t("common.listSeparator")) }) : "" }),
        6,
      );
      onAdded();
    },
  });

  return (
    <Modal
      open={open}
      title={t("member.add")}
      okText={t("common.add")}
      width={560}
      onCancel={onClose}
      onOk={() => add.mutate()}
      confirmLoading={add.isPending}
      destroyOnHidden
    >
      <Form form={form} layout="vertical" requiredMark={false}>
        <Form.Item name="subjects" label={t("common.members")} rules={[{ required: true, message: t("member.chooseOne") }]}>
          <SubjectSelect multiple disabledUids={existing} />
        </Form.Item>
        <Form.Item name="role" label={t("common.role")} rules={[{ required: true }]} extra={t("member.roleLimit")}>
          <Select options={roles.map((r) => ({ value: r.key, label: `${r.name} ${r.en}${r.hint ? ` · ${r.hint}` : ""}` }))} />
        </Form.Item>
        {can(instance, "expire") && (
          <Form.Item name="expiry" label={t("member.expires")} extra={t("member.expiryNote")}>
            <Select options={EXPIRY} />
          </Form.Item>
        )}
      </Form>
      {can(instance, "create_user") ? (
        <Hint tone="ok">{t("member.autoCreate", { name: instance.name })}</Hint>
      ) : (
        <Hint tone="warn">{t("member.cantAutoCreate", { instance: cannotReason(instance, "create_user") })}</Hint>
      )}
      {add.error && <Alert type="error" showIcon message={errorText(add.error)} style={{ marginTop: 12 }} />}
    </Modal>
  );
}
