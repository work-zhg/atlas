"use client";

import { Icon } from "@atlas/ui";
import { useState } from "react";

import type { Description } from "@/api/descriptions";
import type { GwServiceDetail } from "@/api/mcp-gateway";
import { Block } from "@/components/flow/Flow";
import { DescriptionBox } from "@/features/descriptions/DescriptionBox";
import { t } from "@/i18n";
import { keyOf, type Tested } from "./descriptions";
import styles from "./mcp.module.css";

export function SuggestionCards({ service, tested }: { service: GwServiceDetail; tested: Tested }) {
  const [listed, setListed] = useState<string[]>([]);
  const [adopted, setAdopted] = useState<string[]>([]);
  const fresh = tested.weak.map(keyOf).filter((key) => !listed.includes(key));
  if (fresh.length > 0) setListed([...listed, ...fresh]);

  return tested.all
    .filter((one) => listed.includes(keyOf(one)))
    .map((one) => (
      <SuggestionCard
        key={keyOf(one)}
        one={one}
        service={service}
        adopted={adopted.includes(keyOf(one))}
        onAdopt={async (text) => {
          await tested.save(one, text);
          setAdopted((had) => [...had, keyOf(one)]);
        }}
        onRetry={tested.retry}
      />
    ));
}

interface SuggestionCardProps {
  one: Description;
  service: GwServiceDetail;
  adopted: boolean;
  onAdopt: (text: string) => Promise<void>;
  onRetry: () => void;
}

function SuggestionCard({ one, service, adopted, onAdopt, onRetry }: SuggestionCardProps) {
  const tool = one.kind === "tool" ? service.tools.find((x) => x.name === one.name) : undefined;
  const isService = one.kind === "service";
  return (
    <Block>
      <div className={styles.cardHead}>
        <b className={isService ? undefined : styles.mono}>{isService ? t("mcp.serviceAbout") : one.name}</b>
        {adopted && !one.suggestion && (
          <span className={styles.done}>
            <Icon name="check" size={14} />
            {t("mcp.adoptedOne")}
          </span>
        )}
      </div>
      <DescriptionBox
        result={one}
        text={isService ? service.description : (tool?.scene ?? "")}
        original={tool?.description}
        adopted={service.status === "draft" ? t("common.saved") : t("mcp.adoptedNow")}
        onSave={onAdopt}
        onRetry={onRetry}
      />
    </Block>
  );
}
