"use client";

/**
 * 添加成员：选平台成员（人或数字员工）、角色（不高于自己）、到期（只有 GitLab）。
 * 没有账号的人：实例能建就当场建（人用平台账号和公司邮箱，数字员工建成外部用户）；GitHub 只能先邀请。
 */
import { errorText } from "@atlas/ui";
import { useMutation } from "@tanstack/react-query";
import { Alert, App, Form, Modal, Select } from "antd";
import { useEffect } from "react";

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
  { value: "", label: "不过期" },
  { value: "30", label: "30 天" },
  { value: "90", label: "90 天" },
  { value: "180", label: "半年" },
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
  /** 项目或群组在实例上的编号 */
  id: string;
  /** 能授的角色（已经按「不高于自己」截好） */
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
        `已添加 ${results.length} 人${created.length ? `，并创建了账号 ${created.join("、")}（本人用公司邮箱在实例上「忘记密码」设一次密码）` : ""}`,
        6,
      );
      onAdded();
    },
  });

  return (
    <Modal
      open={open}
      title="添加成员"
      okText="添加"
      width={560}
      onCancel={onClose}
      onOk={() => add.mutate()}
      confirmLoading={add.isPending}
      destroyOnHidden
    >
      <Form form={form} layout="vertical" requiredMark={false}>
        <Form.Item name="subjects" label="成员" rules={[{ required: true, message: "选至少一个成员" }]}>
          <SubjectSelect multiple disabledUids={existing} />
        </Form.Item>
        <Form.Item name="role" label="角色" rules={[{ required: true }]} extra="授出的角色不能高于你自己">
          <Select options={roles.map((r) => ({ value: r.key, label: `${r.name} ${r.en}${r.hint ? ` · ${r.hint}` : ""}` }))} />
        </Form.Item>
        {can(instance, "expire") && (
          <Form.Item name="expiry" label="到期" extra="到期由实例自己收回权限">
            <Select options={EXPIRY} />
          </Form.Item>
        )}
      </Form>
      {can(instance, "create_user") ? (
        <Hint tone="ok">没有账号的人当场在 {instance.name} 上创建；数字员工建成外部用户，只能看到被授权的项目</Hint>
      ) : (
        <Hint tone="warn">{cannotReason(instance, "create_user")}：没有账号的人加不进来，要先在成员页邀请</Hint>
      )}
      {add.error && <Alert type="error" showIcon message={errorText(add.error)} style={{ marginTop: 12 }} />}
    </Modal>
  );
}
