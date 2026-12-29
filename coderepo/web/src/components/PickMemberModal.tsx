"use client";

import { errorText, PersonAvatar, useDebounced } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { Alert, Modal, Select } from "antd";
import { useEffect, useState } from "react";

import { t } from "@/i18n";
import { api } from "@/lib/api";
import type { Subject } from "@/lib/types";


function useDirectory(q: string) {
  return useQuery({
    queryKey: ["directory", q],
    queryFn: () => api.get("/directory", { q }),
    staleTime: 60_000,
  });
}

export function SubjectSelect({
  value,
  onChange,
  multiple,
  disabledUids,
}: {
  value?: string | string[];
  onChange?: (v: string | string[]) => void;
  multiple?: boolean;
  disabledUids?: Set<string>;
}) {
  const [q, setQ] = useState("");
  const { data = [], isFetching } = useDirectory(useDebounced(q.trim(), 300));
  return (
    <Select
      mode={multiple ? "multiple" : undefined}
      showSearch
      value={value}
      onChange={onChange}
      filterOption={false}
      onSearch={setQ}
      loading={isFetching}
      placeholder={t("member.search")}
      notFoundContent={isFetching ? t("common.loading") : t("common.nothingFound")}
      optionLabelProp="label"
      options={data.map((s) => ({
        value: s.uid,
        label: s.name,
        disabled: disabledUids?.has(s.uid),
        title: disabledUids?.has(s.uid) ? t("member.already") : undefined,
        children: undefined,
        render: s,
      }))}
      optionRender={(o) => {
        const s = (o.data as { render: Subject }).render;
        return (
          <div className="cr-row">
            <PersonAvatar name={s.name} digital={s.kind === "digital"} size={22} />
            <span>{s.name}</span>
            <span className="cr-xs cr-muted">
              {s.kind === "digital" ? t("member.digitalOwner", { owner: s.owner_name ?? "—" }) : (s.email ?? s.account)}
            </span>
          </div>
        );
      }}
    />
  );
}

export function PickMemberModal({
  open,
  title,
  hint,
  loading,
  error,
  onClose,
  onPick,
}: {
  open: boolean;
  title: string;
  hint?: string;
  loading?: boolean;
  error?: unknown;
  onClose: () => void;
  onPick: (uid: string) => void;
}) {
  const [uid, setUid] = useState<string | undefined>();
  useEffect(() => {
    if (open) setUid(undefined);
  }, [open]);
  return (
    <Modal
      open={open}
      title={title}
      okText={t("account.link")}
      okButtonProps={{ disabled: !uid }}
      confirmLoading={loading}
      onCancel={onClose}
      onOk={() => uid && onPick(uid)}
      destroyOnHidden
    >
      {hint && <p className="cr-sm cr-muted">{hint}</p>}
      <SubjectSelect value={uid} onChange={(v) => setUid(v as string)} />
      {!!error && <Alert type="error" showIcon message={errorText(error)} style={{ marginTop: 12 }} />}
    </Modal>
  );
}
