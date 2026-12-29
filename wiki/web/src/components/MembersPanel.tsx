"use client";

import { DataTable, errorText, Icon, PersonAvatar, Rich, RowActions, useDebounced } from "@atlas/ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Select } from "antd";
import { useMemo, useState, type ReactNode } from "react";

import { t } from "@/i18n";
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
        label: t("common.user"),
        options: users.map((u) => ({ value: `user:${u.id}`, label: t("member.option", { name: u.name, account: u.type === "digital" ? t("common.digitalEmployee") : u.account }), disabled: taken.has(u.id) })),
      },
      { label: t("common.department"), options: found.map((d) => ({ value: `dept:${d.id}`, label: d.name, disabled: taken.has(d.id) })) },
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
        placeholder={t("member.search")}
        aria-label={t("common.members")}
        value={picked}
        options={options}
        loading={people.isFetching}
        notFoundContent={failed ? errorText(failed) : q ? t("member.noMatch") : t("member.placeholder")}
        onSearch={setTyped}
        onChange={(next) => {
          setPicked(next);
          setTyped("");
        }}
      />
      <Select<GrantLevel> value={level} options={LEVEL_OPTIONS} onChange={setLevel} aria-label={t("common.role")} style={{ width: 96 }} />
      <Button type="primary" disabled={!picked.length} loading={add.isPending} onClick={() => add.mutate()}>
        {t("common.add")}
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
      title: t("member.confirmRemoveAccount", { username }),
      okText: t("common.remove"),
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
          <h3 className="wk-h3">{t("member.inherited")}</h3>
          {above.map((m) => (
            <div key={m.uid}>
              {m.name} <span className="wk-sub">{t("member.gitRoleIs", { level: LEVELS[m.level] })}</span>
            </div>
          ))}
          <div className="wk-sub">{t("member.inheritedNote")}</div>
        </>
      )}
      {unlinked.length > 0 && (
        <>
          <h3 className="wk-h3">{t("member.unlinked")}</h3>
          <DataTable
            inset
            rowKey="username"
            dataSource={unlinked}
            columns={[
              { title: t("member.gitAccount"), dataIndex: "username" },
              { title: t("member.gitRole"), width: 160, render: (_, m) => `${m.role}${m.inherited ? t("member.fromParent") : ""}` },
              {
                title: t("common.actions"),
                width: 80,
                render: (_, m) => !m.inherited && <RowActions items={[{ key: "remove", label: t("common.remove"), danger: true, onClick: () => drop(m.username) }]} />,
              },
            ]}
          />
          <div className="wk-sub">{t("member.linkFirst")}</div>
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
      message={project.push_rule === "owner" ? t("member.branchLimited") : t("member.branchClosed")}
      action={
        git.data?.rules_url && (
          <a href={git.data.rules_url} target="_blank" rel="noreferrer">
            {t("repo.settings")}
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
      title: t("member.confirmRemove", { name: row.name }),
      okText: t("common.remove"),
      okButtonProps: { danger: true },
      onOk: () => run(() => api.del(`/projects/${project.id}/members/${row.id}`)),
    });

  const state = (issue: SyncIssue) => (
    <div className={`${styles.issue} ${issue.error ? styles.bad : ""}`}>
      {issue.error ? (
        <>
          <Rich>{t.rich("member.syncFailed", { error: issue.error, a: (said) => <a onClick={retry}>{said}</a> })}</Rich>
        </>
      ) : (
        t("member.syncing")
      )}
    </div>
  );
  const shown = new Set(items.map((m) => m.subject_id));
  const others = issues.filter((i) => !shown.has(i.uid));
  const rows: Row[] = [
    ...(project.visibility === "public"
      ? [{ id: EVERYONE, type: "user" as const, subject_id: EVERYONE, name: t("member.everyone"), level: "READ" as const, digital: false }]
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
            title: t("common.member"),
            minWidth: 200,
            render: (_, row) => {
              const issue = issues.find((i) => i.uid === row.subject_id);
              const above = git.data?.inherited.some((m) => m.uid === row.subject_id);
              const note = issue ? state(issue) : above && <div className={styles.issue}>{t("member.gitInherited")}</div>;
              return <Who row={row} note={note} />;
            },
          },
          {
            title: t("common.type"),
            width: 96,
            render: (_, row) => (row.id === EVERYONE ? t("project.publicProject") : row.type === "dept" ? t("common.department") : row.digital ? t("common.digitalEmployee") : t("common.user")),
          },
          {
            title: t("common.role"),
            width: 116,
            render: (_, row) =>
              row.id === EVERYONE ? (
                LEVELS.READ
              ) : (
                <Select<GrantLevel>
                  value={row.level}
                  options={LEVEL_OPTIONS}
                  aria-label={t("member.roleOf", { name: row.name })}
                  style={{ width: 92 }}
                  onChange={(level) => void run(() => api.patch(`/projects/${project.id}/members/${row.id}`, { level }))}
                />
              ),
          },
          {
            title: t("common.actions"),
            width: 80,
            render: (_, row) => row.id !== EVERYONE && <RowActions items={[{ key: "remove", label: t("common.remove"), danger: true, onClick: () => remove(row) }]} />,
          },
        ]}
      />
      {others.length > 0 && (
        <>
          <h3 className="wk-h3">{t("member.notSynced")}</h3>
          {others.map((i) => (
            <div key={i.uid}>
              {i.name}
              {i.leaving && <span className="wk-sub">{t("member.removedMark")}</span>}
              {state(i)}
            </div>
          ))}
        </>
      )}
      <InGit project={project} shown={shown} />
    </>
  );
}
