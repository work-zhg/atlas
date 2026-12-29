"use client";

import { errorText } from "@atlas/ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { App, Form, Input, Modal } from "antd";
import { useEffect } from "react";

import { t } from "@/i18n";
import { api } from "@/lib/api";
import type { User } from "@/lib/types";

import { DeptSelect, showOnce, useLoginInfo } from "./common";

interface UserValues {
  name: string;
  account: string;
  email: string;
  phone?: string;
  dept_id: string;
}

export function UserForm({
  open,
  user,
  presetDept,
  onClose,
}: {
  open: boolean;
  user?: User | null;
  presetDept?: string;
  onClose: () => void;
}) {
  const [form] = Form.useForm();
  const qc = useQueryClient();
  const { message, modal } = App.useApp();
  const loginInfo = useLoginInfo();

  useEffect(() => {
    if (!open) return;
    form.resetFields();
    form.setFieldsValue(
      user
        ? { name: user.name, account: user.account, email: user.email, phone: user.phone ?? "", dept_id: user.dept_id }
        : { dept_id: presetDept },
    );
  }, [open, user, presetDept, form]);

  const save = useMutation({
    mutationFn: async (v: UserValues) => {
      if (user) {
        const r = await api.patch(`/users/${user.id}`, {
          name: v.name,
          email: v.email,
          phone: v.phone || null,
          dept_id: v.dept_id,
          version: user.version,
        });
        return { cleared: r.leaders_cleared, temp: null as string | null, account: user.account, name: v.name };
      }
      const r = await api.post("/users", { ...v, phone: v.phone || null });
      return { cleared: [] as string[], temp: r.temp_password, account: r.user.account, name: r.user.name };
    },
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ["users"] });
      qc.invalidateQueries({ queryKey: ["user"] });
      qc.invalidateQueries({ queryKey: ["org"] });
      onClose();
      if (r.temp) {
        showOnce(modal, t("user.createdTitle", { name: r.name }), loginInfo(r.account, r.temp), t("user.tempOnce"));
      } else if (r.cleared.length) {
        message.warning(t("user.savedCleared", { names: r.cleared.join(t("org.nameJoin")) }));
      } else {
        message.success(t("common.saved"));
      }
    },
    onError: (e) => message.error(errorText(e)),
  });

  return (
    <Modal
      open={open}
      title={user ? t("user.editTitle", { name: user.name }) : t("user.new")}
      onCancel={onClose}
      onOk={() => form.submit()}
      confirmLoading={save.isPending}
      okText={t("common.save")}
      width={560}
      destroyOnHidden
    >
      <Form form={form} layout="vertical" onFinish={(v) => save.mutate(v)} requiredMark>
        <Form.Item name="name" label={t("user.name")} rules={[{ required: true, message: t("signup.enterYourName") }]}>
          <Input maxLength={32} />
        </Form.Item>
        <Form.Item
          name="account"
          label={t("common.account")}
          extra={user ? t("user.accountFixed") : t("user.accountRule")}
          rules={[{ required: true, pattern: /^[a-z0-9._]{3,32}$/, message: t("user.badAccount") }]}
        >
          <Input disabled={!!user} />
        </Form.Item>
        <Form.Item name="email" label={t("common.email")} rules={[{ required: true, type: "email", message: t("user.badEmail") }]}>
          <Input />
        </Form.Item>
        <Form.Item name="phone" label={t("user.phone")} rules={[{ pattern: /^(1\d{10})?$/, message: t("user.phoneRule") }]}>
          <Input />
        </Form.Item>
        <Form.Item name="dept_id" label={t("common.department")} rules={[{ required: true, message: t("user.chooseDept") }]}>
          <DeptSelect />
        </Form.Item>
        {!user && <div className="uc-muted">{t("user.newNote")}</div>}
      </Form>
    </Modal>
  );
}
