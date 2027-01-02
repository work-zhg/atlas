"use client";

import { ErrorBox, errorText, SearchInput, useDebounced } from "@atlas/ui";
import { App as AntdApp, Button, Checkbox, Modal } from "antd";
import { useState } from "react";

import { useAgents } from "@/api/agents";
import { type GwMemberIn, type GwMemberKind, useGwAgents, useGwUsers } from "@/api/mcp-gateway";
import { t } from "@/i18n";
import styles from "./mcp.module.css";

interface Found {
  id: string;
  name: string;
  note: string;
  holder?: string;
}

const WAIT_MS = 250;

function useFound(kind: GwMemberKind, q: string) {
  const agent = kind === "agent";
  const named = useGwAgents(q, agent);
  const visible = useAgents({ status: "enabled", q: q || undefined }, agent);
  const users = useGwUsers(q, !agent);
  if (!agent)
    return {
      found: q ? (users.data ?? []).map((one): Found => ({ id: one.id, name: one.name, note: one.account })) : [],
      error: users.error,
    };
  const mine = (visible.data?.data ?? []).map(
    (one): Found => ({ id: one.id, name: one.name, note: "", holder: one.digital_employee_uid ?? undefined }),
  );
  const rest = (named.data ?? []).filter((one) => !mine.some((x) => x.id === one.id)).map((one): Found => ({ ...one, note: "" }));
  return { found: [...mine, ...rest], error: named.error };
}

interface PickerProps {
  kind: GwMemberKind;
  title: string;
  had: string[];
  single?: boolean;
  onAdd: (picked: Found[]) => Promise<unknown>;
  onClose: () => void;
}

function Picker({ kind, title, had, single, onAdd, onClose }: PickerProps) {
  const { message } = AntdApp.useApp();
  const [q, setQ] = useState("");
  const [picked, setPicked] = useState<Found[]>([]);
  const [saving, setSaving] = useState(false);
  const needle = useDebounced(q.trim(), WAIT_MS);
  const { found, error } = useFound(kind, needle);
  const isPicked = (id: string) => picked.some((one) => one.id === id);
  const list = [...picked, ...found.filter((one) => !isPicked(one.id) && !had.includes(one.id))];
  const flip = (one: Found) => {
    if (isPicked(one.id)) setPicked(picked.filter((x) => x.id !== one.id));
    else setPicked(single ? [one] : [...picked, one]);
  };
  const save = async () => {
    setSaving(true);
    try {
      await onAdd(picked);
      onClose();
    } catch (e) {
      message.error(errorText(e as Error));
      setSaving(false);
    }
  };

  return (
    <Modal
      open
      title={title}
      onCancel={onClose}
      footer={[
        <Button key="cancel" onClick={onClose}>
          {t("common.cancel")}
        </Button>,
        <Button key="add" type="primary" disabled={picked.length === 0} loading={saving} onClick={() => void save()}>
          {picked.length > 0 ? t("scope.addCount", { count: picked.length }) : t("common.add")}
        </Button>,
      ]}
    >
      <SearchInput
        autoFocus
        width="100%"
        value={q}
        onChange={setQ}
        placeholder={kind === "agent" ? t("scope.searchAgents") : t("scope.searchPeople")}
      />
      <ErrorBox error={error} />
      <ul className={styles.picks}>
        {list.map((one) => (
          <li key={one.id}>
            <Checkbox checked={isPicked(one.id)} onChange={() => flip(one)}>
              <b>{one.name}</b>
              <span className={styles.faint}>{one.note}</span>
            </Checkbox>
          </li>
        ))}
      </ul>
      {list.length === 0 && (
        <p className={styles.nothing}>{kind === "person" && !needle ? t("scope.searchFirst") : t("scope.nobodyFound")}</p>
      )}
    </Modal>
  );
}

interface AddMembersProps {
  kind: GwMemberKind;
  had: string[];
  onAdd: (members: GwMemberIn[]) => Promise<unknown>;
  onClose: () => void;
}

export function AddMembers({ kind, had, onAdd, onClose }: AddMembersProps) {
  return (
    <Picker
      kind={kind}
      title={kind === "agent" ? t("scope.addAgents") : t("scope.addPeople")}
      had={had}
      onAdd={(picked) => onAdd(picked.map(({ id, name, holder }) => ({ kind, id, name, tools: null, holder_uid: holder })))}
      onClose={onClose}
    />
  );
}

interface AddOwnerProps {
  had: string[];
  onAdd: (userId: string) => Promise<unknown>;
  onClose: () => void;
}

export function AddOwner({ had, onAdd, onClose }: AddOwnerProps) {
  return (
    <Picker kind="person" title={t("scope.addOwner")} had={had} single onAdd={([one]) => onAdd(one!.id)} onClose={onClose} />
  );
}
