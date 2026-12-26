"use client";

import { uc } from "@atlas/ops-ui";
import { ErrorBox, FormDrawer } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { Checkbox, Form, Input, Skeleton, Tabs } from "antd";
import { useState } from "react";

import { useAct } from "@/lib/act";
import type { RoleInfo } from "@/lib/types";

interface RoleForm {
  name: string;
  description?: string;
  operation_ids: string[];
  menu_ids: string[];
}

const Option = ({ id, name, code }: { id: string; name: string; code: string | null }) => (
  <Checkbox value={id} className="ops-opt">
    {name}
    <div className="ops-sub ops-mono">{code}</div>
  </Checkbox>
);

export function RoleDrawer({ appId, role, editable, hint, onClose }: { appId: string; role: RoleInfo; editable: boolean; hint: string; onClose: () => void }) {
  const act = useAct();
  const [form] = Form.useForm<RoleForm>();
  const detail = useQuery({ queryKey: ["role", role.id], queryFn: () => uc.get(`/roles/${role.id}`) });
  const ops = useQuery({ queryKey: ["app-ops", appId], queryFn: () => uc.get(`/apps/${appId}/operations`) });
  const menus = useQuery({ queryKey: ["app-menus", appId], queryFn: () => uc.get(`/apps/${appId}/menus`) });
  const [busy, setBusy] = useState(false);
  const modules = [...new Set((ops.data ?? []).map((o) => o.module))];
  const pickable = (menus.data ?? []).filter((m) => m.type === "menu" && !m.is_public);
  const ready = detail.data && ops.data && menus.data;

  async function save(v: RoleForm) {
    setBusy(true);
    const ok = await act(
      async () => {
        await uc.patch(`/roles/${role.id}`, { name: v.name, description: v.description });
        await uc.put(`/roles/${role.id}/operations`, { ids: v.operation_ids });
        await uc.put(`/roles/${role.id}/menus`, { ids: v.menu_ids });
      },
      "已保存，对所有企业生效",
      [["app-roles", appId], ["role", role.id], ["app-ops", appId]],
    );
    setBusy(false);
    if (ok) onClose();
  }

  return (
    <FormDrawer
      title={editable ? "编辑角色" : role.name}
      width={680}
      busy={busy}
      disabled={!editable || !ready}
      hint={editable ? undefined : hint}
      onClose={onClose}
      onSubmit={() => form.submit()}
    >
      <ErrorBox error={detail.error ?? ops.error ?? menus.error} />
      {!ready ? (
        <Skeleton active />
      ) : (
        <Form<RoleForm>
          form={form}
          layout="vertical"
          disabled={!editable}
          initialValues={{
            name: role.name,
            description: role.description ?? "",
            operation_ids: detail.data.operation_ids,
            menu_ids: detail.data.menu_ids,
          }}
          onFinish={(v) => void save(v)}
        >
          <div className="ops-cols-2">
            <Form.Item name="name" label="名称" rules={[{ required: true, whitespace: true, message: "请输入名称" }]}>
              <Input />
            </Form.Item>
            <Form.Item label="编码">
              <Input className="ops-mono" disabled value={role.code} />
            </Form.Item>
          </div>
          <Form.Item name="description" label="描述">
            <Input />
          </Form.Item>
          <Tabs
            items={[
              {
                key: "ops",
                label: "操作权限",
                forceRender: true,
                children: modules.length ? (
                  <Form.Item name="operation_ids" noStyle>
                    <Checkbox.Group style={{ display: "block" }}>
                      {modules.map((m) => (
                        <div key={m}>
                          <div className="ops-subhead">{m}</div>
                          <div className="ops-checks">
                            {ops.data.filter((o) => o.module === m).map((o) => (
                              <Option key={o.id} id={o.id} name={o.name} code={o.code} />
                            ))}
                          </div>
                        </div>
                      ))}
                    </Checkbox.Group>
                  </Form.Item>
                ) : (
                  <span className="ops-muted">暂无操作码</span>
                ),
              },
              {
                key: "menus",
                label: "菜单权限",
                forceRender: true,
                children: pickable.length ? (
                  <Form.Item name="menu_ids" noStyle>
                    <Checkbox.Group className="ops-checks">
                      {pickable.map((m) => (
                        <Option key={m.id} id={m.id} name={m.name} code={m.path} />
                      ))}
                    </Checkbox.Group>
                  </Form.Item>
                ) : (
                  <span className="ops-muted">暂无按角色控制的菜单</span>
                ),
              },
            ]}
          />
        </Form>
      )}
    </FormDrawer>
  );
}
