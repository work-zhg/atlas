"use client";

import { ErrorBox, Icon } from "@atlas/ui";
import type { ChatRef } from "@atlas/web-core";
import type { UseQueryResult } from "@tanstack/react-query";
import { Button, Drawer, Spin } from "antd";
import { useMemo, useState } from "react";

import { t } from "../i18n";
import { touchedFiles } from "./changed";
import { usePageLink } from "./chat";
import { Directory } from "./Directory";
import styles from "./references.module.css";
import { projectOf } from "./refs";
import type { Changes, ReferenceSource } from "./source";
import type { References } from "./useReferences";

interface Props {
  source: ReferenceSource;
  references?: References;
  mentioned?: readonly ChatRef[];
  changes?: UseQueryResult<Changes>;
  actsAs?: string;
}

export function SourceButton({ source, references, mentioned = [], changes, actsAs }: Props) {
  const pageLink = usePageLink();
  const [open, setOpen] = useState(false);
  const touched = useMemo(() => touchedFiles(changes?.data), [changes?.data]);
  const refs = references?.refs.filter((r) => r.system === source.system) ?? [];
  const used = () => {
    const changed = [...(changes?.data?.changes ?? [])].reverse().map((c) => c.project_id);
    const said = mentioned.filter((r) => r.system === source.system).map(projectOf);
    return [...new Set([...refs.map(projectOf), ...changed, ...said])];
  };
  return (
    <>
      <Button size="small" type="text" icon={<Icon name={source.icon} size={15} />} aria-haspopup="dialog" onClick={() => setOpen(true)}>
        {source.name}
        {touched.length > 0 && (
          <span className={styles.faint} title={t("change.inChat", { count: touched.length })}>
            {touched.length}
          </span>
        )}
      </Button>
      <Drawer
        open={open}
        onClose={() => setOpen(false)}
        width={460}
        destroyOnHidden
        title={source.name}
        styles={{ body: { padding: "14px 16px" } }}
        extra={
          <a className={styles.outward} {...pageLink(`${source.home}/`)}>
            <Icon name="external" size={14} />
            {t("reference.open", { source: source.name })}
          </a>
        }
        footer={
          refs.length > 0 && (
            <div className={styles.foot}>
              <span className={styles.faint}>{t("reference.count", { count: refs.length })}</span>
              <Button type="primary" onClick={() => setOpen(false)}>
                {t("common.done")}
              </Button>
            </div>
          )
        }
      >
        {changes?.isLoadingError && <ErrorBox error={changes.error} onRetry={() => void changes.refetch()} />}
        {changes?.isLoading ? (
          <Spin className={styles.loading} />
        ) : (
          <Directory source={source} references={references} used={used()} touched={touched} actsAs={actsAs} />
        )}
      </Drawer>
    </>
  );
}
