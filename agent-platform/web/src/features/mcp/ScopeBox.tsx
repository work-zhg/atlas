"use client";

import { errorText, Icon, PersonAvatar } from "@atlas/ui";
import { App as AntdApp, Button } from "antd";
import { useState } from "react";

import {
  type GwMember,
  type GwMemberKind,
  type GwScope,
  type GwServiceDetail,
  useScopeActions,
} from "@/api/mcp-gateway";
import { Block, Choices, Notice } from "@/components/flow/Flow";
import { t } from "@/i18n";
import { AddMembers } from "./AddMembers";
import styles from "./mcp.module.css";
import { MemberTools } from "./MemberTools";
import { isOn } from "./words";

type Reach = "chosen" | "everyone";

const REACH: { value: Reach; title: string; hint: string }[] = [
  { value: "chosen", title: t("scope.chosen"), hint: t("scope.chosenHint") },
  { value: "everyone", title: t("scope.everyone"), hint: t("scope.everyoneHint") },
];

const GROUPS: { kind: GwMemberKind; title: string; hint: string }[] = [
  { kind: "agent", title: t("common.agents"), hint: t("scope.agentsHint") },
  { kind: "person", title: t("scope.people"), hint: t("scope.peopleHint") },
];

export function ScopeBox({ service, scope }: { service: GwServiceDetail; scope: GwScope }) {
  const { modal, message } = AntdApp.useApp();
  const actions = useScopeActions(service.name);
  const [adding, setAdding] = useState<GwMemberKind>();
  const [choosing, setChoosing] = useState<GwMember>();
  const live = service.status !== "draft";
  const edit = scope.can_edit;
  const risky = service.tools.filter((one) => isOn(one) && one.effect !== "read").length;
  const failed = (e: Error) => void message.error(errorText(e));

  const turnTo = (reach: Reach) => {
    const everyone = reach === "everyone";
    const run = () => actions.everyone.mutateAsync(everyone).catch(failed);
    if (!live) return void run();
    modal.confirm({
      title: everyone ? t("scope.toEveryone") : t("scope.toChosen"),
      content: everyone
        ? t("scope.toEveryoneNote")
        : scope.members.length > 0
          ? t("scope.toChosenNote")
          : t("scope.toNobodyNote"),
      onOk: run,
    });
  };
  const remove = (member: GwMember) => {
    const run = () => actions.remove.mutateAsync(member).catch(failed);
    if (!live) return void run();
    modal.confirm({
      title: t("scope.removeMember", { name: member.name }),
      content:
        member.kind === "agent"
          ? t("scope.removeAgentNote", { service: service.display_name })
          : t("scope.removePersonNote", { name: member.name, service: service.display_name }),
      okText: t("common.remove"),
      okButtonProps: { danger: true },
      onOk: run,
    });
  };

  return (
    <>
      {!edit && <Notice tone="plain" title={t("scope.ownersOnly")} />}
      <Choices
        label={t("scope.title")}
        value={scope.everyone ? "everyone" : "chosen"}
        options={REACH}
        disabled={!edit || actions.everyone.isPending}
        onChange={turnTo}
      />
      {scope.everyone && risky > 0 && (
        <Notice tone="warn" title={t("scope.riskyTools", { count: risky })}>
          {t("scope.riskyNote")}
        </Notice>
      )}
      {!scope.everyone &&
        GROUPS.map(({ kind, title, hint }) => (
          <Block key={kind}>
            <div className={styles.groupHead}>
              <div>
                <b>{title}</b>
                <div className={styles.hint}>{hint}</div>
              </div>
              {edit && (
                <Button icon={<Icon name="plus" size={14} />} onClick={() => setAdding(kind)}>
                  {t("common.add")}
                </Button>
              )}
            </div>
            <MemberList
              members={scope.members.filter((one) => one.kind === kind)}
              edit={edit}
              onChoose={setChoosing}
              onRemove={remove}
            />
          </Block>
        ))}
      {adding && (
        <AddMembers
          kind={adding}
          had={scope.members.filter((one) => one.kind === adding).map((one) => one.id)}
          onAdd={(members) => actions.put.mutateAsync(members)}
          onClose={() => setAdding(undefined)}
        />
      )}
      {choosing && (
        <MemberTools
          member={choosing}
          tools={service.tools.filter(isOn)}
          onSave={(tools) => actions.put.mutateAsync([{ kind: choosing.kind, id: choosing.id, name: choosing.name, tools }])}
          onClose={() => setChoosing(undefined)}
        />
      )}
    </>
  );
}

interface MemberListProps {
  members: GwMember[];
  edit: boolean;
  onChoose: (member: GwMember) => void;
  onRemove: (member: GwMember) => void;
}

function MemberList({ members, edit, onChoose, onRemove }: MemberListProps) {
  if (members.length === 0) return null;
  return (
    <ul className={styles.members}>
      {members.map((one) => {
        const tools = one.tools ? t("scope.toolCount", { count: one.tools.length }) : t("scope.allTools");
        return (
          <li key={one.id}>
            {one.kind === "agent" ? (
              <span className={styles.agentIcon}>
                <Icon name="bot" size={14} />
              </span>
            ) : (
              <PersonAvatar name={one.name} />
            )}
            <b>{one.name || one.id}</b>
            {edit ? <a onClick={() => onChoose(one)}>{tools}</a> : <span className={styles.faint}>{tools}</span>}
            {edit && (
              <Button
                type="text"
                size="small"
                aria-label={t("scope.removeMember", { name: one.name })}
                icon={<Icon name="x" size={14} />}
                onClick={() => onRemove(one)}
              />
            )}
          </li>
        );
      })}
    </ul>
  );
}
