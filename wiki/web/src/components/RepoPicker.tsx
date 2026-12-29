"use client";

import { ErrorBox, errorText, LoadMore, useDebounced } from "@atlas/ui";
import { Alert, Select, Spin } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { LEVELS, type RepoRef, useRepoChoices, useRepoPreview } from "@/lib/hooks";
import type { RepoPreview, Visibility } from "@/lib/types";

import styles from "./settings.module.css";

const keyOf = (r: RepoRef) => `${r.instance_id}/${r.remote_id}`;

export function refusalOf(repo: RepoPreview, visibility: Visibility): string | null {
  if (repo.used) return t("repo.used");
  if (repo.too_many_files) return t("repo.tooMany");
  if (repo.open_to_all && visibility === "private") return t("repo.visibleToAll");
  return null;
}

function Imported({ repo }: { repo: RepoPreview }) {
  const { members, unlinked } = repo;
  return (
    <>
      <div className="wk-sub">
        {t("repo.importMembers", { members: members.length, more: unlinked.length > 0 ? t("repo.unlinkedSkipped", { count: unlinked.length }) : "" })}
      </div>
      <ul className={styles.imported} aria-label={t("repo.imported")}>
        {members.map((m) => (
          <li key={m.uid}>
            {m.name}
            <span className="wk-sub">
              {LEVELS[m.level]}
              {m.inherited && t("repo.fromParent")}
            </span>
          </li>
        ))}
      </ul>
    </>
  );
}

interface RepoPickerProps {
  id?: string;
  value?: RepoRef;
  onChange?: (repo: RepoRef) => void;
  visibility: Visibility;
}

export function RepoPicker({ id, value, onChange, visibility }: RepoPickerProps) {
  const [typed, setTyped] = useState("");
  const choices = useRepoChoices(useDebounced(typed.trim(), 250));
  const preview = useRepoPreview(value ?? null);
  const items = choices.data?.pages.flatMap((p) => p.items) ?? [];
  const refusal = preview.data && refusalOf(preview.data, visibility);
  return (
    <>
      <Select<string>
        id={id}
        showSearch
        filterOption={false}
        style={{ width: "100%" }}
        aria-label={t("repo.choose")}
        placeholder={t("repo.search")}
        value={value && keyOf(value)}
        loading={choices.isFetching}
        notFoundContent={choices.error ? errorText(choices.error) : choices.isLoading ? <Spin size="small" /> : t("repo.none")}
        onSearch={setTyped}
        onChange={(key) => {
          const picked = items.find((c) => keyOf(c) === key);
          if (picked) onChange?.({ instance_id: picked.instance_id, remote_id: picked.remote_id });
        }}
        options={items.map((c) => ({
          value: keyOf(c),
          label: `${c.instance_name} / ${c.path}${c.used ? t("repo.usedMark", { used: c.used_by ? t("repo.usedBy", { name: c.used_by }) : t("repo.usedAlready") }) : ""}`,
          disabled: c.used,
        }))}
        popupRender={(menu) => (
          <>
            {menu}
            <LoadMore query={choices} />
          </>
        )}
      />
      {choices.data?.pages[0]?.notices.map((n) => (
        <div key={n} className="wk-sub">
          {n}
        </div>
      ))}
      <div className={styles.preview}>
        {preview.isFetching ? (
          <Spin size="small" />
        ) : preview.error ? (
          <ErrorBox error={preview.error} onRetry={() => void preview.refetch()} />
        ) : refusal ? (
          <Alert type="warning" showIcon message={refusal} />
        ) : (
          preview.data && <Imported repo={preview.data} />
        )}
      </div>
    </>
  );
}
