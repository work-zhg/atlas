"use client";

import { errorText, Icon } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";
import { App as AntdApp, Button, Upload } from "antd";
import { useState } from "react";

import { useSampleSkill, useUploadSkill } from "@/api/skill-app";
import type { Draft } from "@/api/skill-types";
import { Spinner } from "@/components/flow/Flow";
import { t } from "@/i18n";
import styles from "./skills.module.css";

interface PackageDropProps {
  slug?: string;
  onDone: (draft: Draft) => void;
}

const problemOf = (e: Error) => {
  const hits = e instanceof ApiError && e.code === "SCAN_BLOCKED" ? (e.details.hits as string[] | undefined) : undefined;
  return hits?.length ? (
    <ul className={styles.problems}>
      {hits.map((one) => (
        <li key={one}>{one}</li>
      ))}
    </ul>
  ) : (
    errorText(e)
  );
};

export function PackageDrop({ slug, onDone }: PackageDropProps) {
  const { message } = AntdApp.useApp();
  const upload = useUploadSkill();
  const sample = useSampleSkill();
  const [name, setName] = useState("");
  const busy = upload.isPending || upload.isSuccess;

  const choose = (file: File) => {
    setName(file.name);
    upload.mutate({ file, slug }, { onSuccess: onDone });
    return false;
  };

  return (
    <div className={styles.drop} data-failed={upload.isError || undefined}>
      <Upload.Dragger accept=".zip" maxCount={1} showUploadList={false} disabled={busy} beforeUpload={choose}>
        {busy ? (
          <div className={styles.uploading}>
            <Spinner />
            {t("draft.uploading", { name })}
          </div>
        ) : (
          <>
            {upload.error ? (
              <div role="alert">
                <b className={styles.badName}>{t("draft.cantUse", { name })}</b>
                <div>{problemOf(upload.error)}</div>
              </div>
            ) : (
              <>
                <span className={styles.dropIcon}>
                  <Icon name="upload" size={24} />
                </span>
                <div>{t("draft.dropHere")}</div>
              </>
            )}
            <Button type="primary" className={styles.choose}>
              {upload.error ? t("draft.chooseAgain") : t("draft.chooseFile")}
            </Button>
          </>
        )}
      </Upload.Dragger>
      <div className={styles.rules}>
        {t("draft.packageRules")}
        <a onClick={() => sample.mutate(undefined, { onError: (e) => message.error(errorText(e)) })}>{t("draft.downloadSample")}</a>
      </div>
    </div>
  );
}
