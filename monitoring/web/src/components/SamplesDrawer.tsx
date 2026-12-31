"use client";

import type { Engine } from "@atlas/api-types/monitoring";
import { EmptyState } from "@atlas/ui";
import { QueryText } from "@atlas/views-ui";
import { Button, Card, Drawer } from "antd";

import { t } from "@/i18n";
import { type Sample, samplesFor } from "@/lib/samples";

import styles from "./biz.module.css";

export function SamplesDrawer({ engine, views, onUse, onClose }: { engine: Engine; views: string[]; onUse: (sample: Sample) => void; onClose: () => void }) {
  const samples = samplesFor(engine, views);
  return (
    <Drawer open width={680} title={t("sample.list")} onClose={onClose}>
      <div className={styles.stack}>
        {samples.length === 0 && <EmptyState>{t("sample.none")}</EmptyState>}
        {samples.map((one) => (
          <Card
            key={one.key}
            size="small"
            title={one.title}
            extra={
              <Button size="small" onClick={() => onUse(one)}>
                {t("sample.use")}
              </Button>
            }
          >
            <QueryText language={engine} text={one.query} />
            <div className={styles.sampleWhen}>
              <span className={styles.sub}>{t("rule.conditions")}</span> <span className={styles.code}>{one.when}</span>
            </div>
          </Card>
        ))}
      </div>
    </Drawer>
  );
}
