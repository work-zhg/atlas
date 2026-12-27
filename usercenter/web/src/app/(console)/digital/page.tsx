"use client";

import {
  CountFilter,
  DataTable,
  ListToolbar,
  PAGE_SIZE,
  PageHead,
  PersonAvatar,
  RowActions,
  SearchInput,
  useDebounced,
  usePaging,
} from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { Tag } from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { PersonCell, StatusTag } from "@/components/common";
import { useUserActions } from "@/components/userActions";
import { api } from "@/lib/api";
import { useCan } from "@/lib/session";
import type { Person, PersonCounts } from "@/lib/types";

export default function DigitalPage() {
  const can = useCan();
  const router = useRouter();
  const [status, setStatus] = useState("all");
  const [typed, setTyped] = useState("");
  const q = useDebounced(typed.trim(), 300);
  const { page, pagination } = usePaging(`${status} ${q}`);
  const actions = useUserActions();
  const list = useQuery({
    queryKey: ["users", "digital", status, q, page],
    queryFn: () => api.get("/users", { type: "digital", status, q, page, size: PAGE_SIZE }),
  });
  const tab = (key: keyof PersonCounts, label: string) => ({ value: key, label, count: list.data?.counts[key] ?? 0 });
  return (
    <>
      <PageHead
        title="数字员工"
        sub="由来源应用自动创建和维护：智能体平台给每个智能体建一个；MCP 网关给每个 Key 也建一个，只用来授权 MCP 服务，所以同一个智能体会有两行。数字员工不能登录、不在组织架构里；权限只来自直接授给它的角色和岗位，授给部门的对它不生效。"
      />
      <ListToolbar>
        <SearchInput placeholder="搜索名称、账号" value={typed} onChange={setTyped} />
        <CountFilter value={status} onChange={setStatus} options={[tab("all", "全部"), tab("active", "正常"), tab("disabled", "已停用")]} />
      </ListToolbar>
      <DataTable<Person>
        rowKey="id"
        loading={list.isLoading}
        error={list.error}
        onRetry={() => void list.refetch()}
        dataSource={list.data?.items ?? []}
        empty={q || status !== "all" ? "没有符合条件的数字员工" : "还没有数字员工：在智能体平台新建智能体以后会自动出现"}
        onOpen={(u) => router.push(`/digital/${u.id}`)}
        pagination={pagination(list.data?.total)}
        columns={[
          { title: "数字员工", render: (_, u) => <PersonCell digital name={u.name} account={u.account} /> },
          {
            title: "负责人",
            render: (_, u) =>
              u.owner ? (
                <span className="uc-row">
                  <PersonAvatar name={u.owner.name} size={22} />
                  {u.owner.name}
                  {u.owner.status === "disabled" && <Tag color="warning">负责人已停用</Tag>}
                </span>
              ) : (
                "—"
              ),
          },
          { title: "来源应用", render: (_, u) => u.source_app?.name ?? "—" },
          { title: "说明", minWidth: 160, render: (_, u) => u.description || <span className="uc-muted">—</span> },
          { title: "岗位", minWidth: 120, render: (_, u) => u.positions?.join("、") || <span className="uc-muted">—</span> },
          { title: "状态", render: (_, u) => <StatusTag status={u.status} /> },
          {
            title: "",
            align: "right",
            render: (_, u) => (
              <RowActions
                items={[
                  can("user:disable") && u.status === "disabled" && { key: "enable", label: "启用", primary: true, onClick: () => void actions.enable(u) },
                  can("user:disable") && u.status !== "disabled" && { key: "disable", label: "停用", danger: true, onClick: () => actions.disable(u) },
                ]}
              />
            ),
          },
        ]}
      />
    </>
  );
}
