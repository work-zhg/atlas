"use client";

import { ErrorBox, errorText, LoadMore, useDebounced } from "@atlas/ui";
import { Alert, Select, Spin } from "antd";
import { useState } from "react";

import { LEVELS, type RepoRef, useRepoChoices, useRepoPreview } from "@/lib/hooks";
import type { RepoPreview, Visibility } from "@/lib/types";

import styles from "./settings.module.css";

const keyOf = (r: RepoRef) => `${r.instance_id}/${r.remote_id}`;

export function refusalOf(repo: RepoPreview, visibility: Visibility): string | null {
  if (repo.used) return "该仓库已被使用";
  if (repo.too_many_files) return "仓库中的文件过多，不能作为 Wiki 项目";
  if (repo.open_to_all && visibility === "private") return "该仓库对全部登录用户可见，不能作为私有项目。请先在代码仓库中改为私有";
  return null;
}

function Imported({ repo }: { repo: RepoPreview }) {
  const { members, unlinked } = repo;
  return (
    <>
      <div className="wk-sub">
        现有的 {members.length} 名成员按 Git 角色导入
        {unlinked.length > 0 && `，${unlinked.length} 个未关联用户的账号不导入`}
      </div>
      <ul className={styles.imported} aria-label="导入的成员">
        {members.map((m) => (
          <li key={m.uid}>
            {m.name}
            <span className="wk-sub">
              {LEVELS[m.level]}
              {m.inherited && "，继承自上级群组"}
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
        aria-label="选择仓库"
        placeholder="搜索仓库"
        value={value && keyOf(value)}
        loading={choices.isFetching}
        notFoundContent={choices.error ? errorText(choices.error) : choices.isLoading ? <Spin size="small" /> : "没有可用的仓库，仅列出本人为 Owner 的仓库"}
        onSearch={setTyped}
        onChange={(key) => {
          const picked = items.find((c) => keyOf(c) === key);
          if (picked) onChange?.({ instance_id: picked.instance_id, remote_id: picked.remote_id });
        }}
        options={items.map((c) => ({
          value: keyOf(c),
          label: `${c.instance_name} / ${c.path}${c.used ? `（${c.used_by ? `已用于「${c.used_by}」` : "已被使用"}）` : ""}`,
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
