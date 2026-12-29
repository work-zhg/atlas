"use client";

import { DataTable, errorText, Icon, PersonAvatar, RowActions, useDebounced } from "@atlas/ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Select } from "antd";
import { useMemo, useState, type ReactNode } from "react";

import { api } from "@/lib/api";
import { LEVELS, useDepts, useGitMembers, useMembers, usePeople } from "@/lib/hooks";
import type { GrantLevel, Member, Project, SyncIssue } from "@/lib/types";

import styles from "./settings.module.css";

const GRANTS: GrantLevel[] = ["READ", "WRITE", "OWNER"];
const LEVEL_OPTIONS = GRANTS.map((value) => ({ value, label: LEVELS[value] }));
const DEPTS_SHOWN = 20;
const EVERYONE = "everyone";

type Row = Pick<Member, "id" | "type" | "name" | "level"> & { subject_id: string; digital: boolean };

function Who({ row, note }: { row: Row; note?: ReactNode }) {
  return (
    <>
      <span className={styles.who}>
        {row.type === "user" && row.id !== EVERYONE ? <PersonAvatar name={row.name} size={22} digital={row.digital} /> : <Icon name="users" />}
        {row.name}
      </span>
      {note}
    </>
  );
}

function AddMember({ project, taken }: { project: Project; taken: Set<string> }) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [typed, setTyped] = useState("");
  const [picked, setPicked] = useState<{ value: string; label: ReactNode }[]>([]);
  const [level, setLevel] = useState<GrantLevel>("WRITE");
  const q = useDebounced(typed.trim(), 250);
  const people = usePeople(q);
  const depts = useDepts();
  const add = useMutation({
    mutationFn: () =>
      api.post(`/projects/${project.id}/members`, {
        level,
        subjects: picked.map(({ value }) => {
          const [type, id] = value.split(":") as ["user" | "dept", string];
          return { type, id };
        }),
      }),
    onSuccess: async () => {
      setPicked([]);
      await qc.invalidateQueries({ queryKey: ["members", project.id] });
    },
    onError: (e) => message.error(errorText(e)),
  });
  const options = useMemo(() => {
    const users = q ? (people.data ?? []) : [];
    const found = (depts.data ?? []).filter((d) => d.name.toLowerCase().includes(q.toLowerCase())).slice(0, DEPTS_SHOWN);
    const groups = [
      {
        label: "用户",
        options: users.map((u) => ({ value: `user:${u.id}`, label: `${u.name}（${u.type === "digital" ? "数字员工" : u.account}）`, disabled: taken.has(u.id) })),
      },
      { label: "部门", options: found.map((d) => ({ value: `dept:${d.id}`, label: d.name, disabled: taken.has(d.id) })) },
    ];
    return groups.filter((g) => g.options.length > 0);
  }, [q, people.data, depts.data, taken]);
  const failed = people.error ?? depts.error;
  return (
    <div className={styles.add}>
      <Select
        mode="multiple"
        labelInValue
        showSearch
        filterOption={false}
        className="wk-grow"
        placeholder="搜索用户、部门、数字员工"
        aria-label="成员"
        value={picked}
        options={options}
        loading={people.isFetching}
        notFoundContent={failed ? errorText(failed) : q ? "没有符合条件的成员" : "输入姓名或账号"}
        onSearch={setTyped}
        onChange={(next) => {
          setPicked(next);
          setTyped("");
        }}
      />
      <Select<GrantLevel> value={level} options={LEVEL_OPTIONS} onChange={setLevel} aria-label="角色" style={{ width: 96 }} />
      <Button type="primary" disabled={!picked.length} loading={add.isPending} onClick={() => add.mutate()}>
        添加
      </Button>
    </div>
  );
}

function InGit({ project, shown }: { project: Project; shown: Set<string> }) {
  const { message, modal } = App.useApp();
  const git = useGitMembers(project.id);
  const above = git.data?.inherited.filter((m) => !shown.has(m.uid)) ?? [];
  const unlinked = git.data?.unlinked ?? [];
  const drop = (username: string) =>
    modal.confirm({
      title: `从仓库中移除账号「${username}」？`,
      okText: "移除",
      okButtonProps: { danger: true },
      onOk: async () => {
        try {
          await api.del(`/projects/${project.id}/members/git/${encodeURIComponent(username)}`);
        } catch (e) {
          message.error(errorText(e));
        }
        await git.refetch();
      },
    });
  return (
    <>
      {above.length > 0 && (
        <>
          <h3 className="wk-h3">上级群组中的人员</h3>
          {above.map((m) => (
            <div key={m.uid}>
              {m.name} <span className="wk-sub">Git 角色为 {LEVELS[m.level]}</span>
            </div>
          ))}
          <div className="wk-sub">以上人员的 Git 角色继承自上级群组，高于此处的授权，请在代码仓库的群组中调整</div>
        </>
      )}
      {unlinked.length > 0 && (
        <>
          <h3 className="wk-h3">未关联的账号</h3>
          <DataTable
            inset
            rowKey="username"
            dataSource={unlinked}
            columns={[
              { title: "Git 账号", dataIndex: "username" },
              { title: "Git 角色", width: 160, render: (_, m) => `${m.role}${m.inherited ? "（上级群组）" : ""}` },
              {
                title: "操作",
                width: 80,
                render: (_, m) => !m.inherited && <RowActions items={[{ key: "remove", label: "移除", danger: true, onClick: () => drop(m.username) }]} />,
              },
            ]}
          />
          <div className="wk-sub">在「代码仓库」中关联用户后，可添加为成员</div>
        </>
      )}
    </>
  );
}

function PushLimit({ project }: { project: Project }) {
  const git = useGitMembers(project.id);
  if (project.push_rule === "write") return null;
  return (
    <Alert
      type="warning"
      showIcon
      style={{ marginBottom: 14 }}
      message={project.push_rule === "owner" ? "默认分支限制了推送，读写成员无法修改" : "默认分支不允许直接推送，成员无法修改"}
      action={
        git.data?.rules_url && (
          <a href={git.data.rules_url} target="_blank" rel="noreferrer">
            仓库设置
          </a>
        )
      }
    />
  );
}

export function MembersPanel({ project }: { project: Project }) {
  const { message, modal } = App.useApp();
  const qc = useQueryClient();
  const members = useMembers(project.id);
  const git = useGitMembers(project.id);
  const items = members.data?.items ?? [];
  const issues = members.data?.issues ?? [];
  const run = async (action: () => Promise<unknown>) => {
    try {
      await action();
    } catch (e) {
      message.error(errorText(e));
    } finally {
      await qc.invalidateQueries({ queryKey: ["members", project.id] });
    }
  };
  const retry = () => void run(() => api.post(`/projects/${project.id}/members/sync`));
  const remove = (row: Row) =>
    modal.confirm({
      title: `移除「${row.name}」？`,
      okText: "移除",
      okButtonProps: { danger: true },
      onOk: () => run(() => api.del(`/projects/${project.id}/members/${row.id}`)),
    });

  const state = (issue: SyncIssue) => (
    <div className={`${styles.issue} ${issue.error ? styles.bad : ""}`}>
      {issue.error ? (
        <>
          Git 同步失败：{issue.error} <a onClick={retry}>重试</a>
        </>
      ) : (
        "Git 同步中"
      )}
    </div>
  );
  const shown = new Set(items.map((m) => m.subject_id));
  const others = issues.filter((i) => !shown.has(i.uid));
  const rows: Row[] = [
    ...(project.visibility === "public"
      ? [{ id: EVERYONE, type: "user" as const, subject_id: EVERYONE, name: "企业全部成员", level: "READ" as const, digital: false }]
      : []),
    ...items.map((m) => ({ ...m, digital: m.user_type === "digital" })),
  ];
  return (
    <>
      <PushLimit project={project} />
      <AddMember project={project} taken={shown} />
      <DataTable<Row>
        inset
        rowKey="id"
        dataSource={members.isLoadingError ? [] : rows}
        loading={members.isLoading}
        error={members.error}
        onRetry={() => void members.refetch()}
        columns={[
          {
            title: "成员",
            minWidth: 200,
            render: (_, row) => {
              const issue = issues.find((i) => i.uid === row.subject_id);
              const above = git.data?.inherited.some((m) => m.uid === row.subject_id);
              const note = issue ? state(issue) : above && <div className={styles.issue}>Git 角色继承自上级群组</div>;
              return <Who row={row} note={note} />;
            },
          },
          {
            title: "类型",
            width: 96,
            render: (_, row) => (row.id === EVERYONE ? "公开项目" : row.type === "dept" ? "部门" : row.digital ? "数字员工" : "用户"),
          },
          {
            title: "角色",
            width: 116,
            render: (_, row) =>
              row.id === EVERYONE ? (
                LEVELS.READ
              ) : (
                <Select<GrantLevel>
                  value={row.level}
                  options={LEVEL_OPTIONS}
                  aria-label={`${row.name}的角色`}
                  style={{ width: 92 }}
                  onChange={(level) => void run(() => api.patch(`/projects/${project.id}/members/${row.id}`, { level }))}
                />
              ),
          },
          {
            title: "操作",
            width: 80,
            render: (_, row) => row.id !== EVERYONE && <RowActions items={[{ key: "remove", label: "移除", danger: true, onClick: () => remove(row) }]} />,
          },
        ]}
      />
      {others.length > 0 && (
        <>
          <h3 className="wk-h3">未同步到 Git 的人员</h3>
          {others.map((i) => (
            <div key={i.uid}>
              {i.name}
              {i.leaving && <span className="wk-sub">（已移除）</span>}
              {state(i)}
            </div>
          ))}
        </>
      )}
      <InGit project={project} shown={shown} />
    </>
  );
}
