import { Icon, type IconName } from "@atlas/ui";
import type { ChatRef } from "@atlas/web-core";

import { t } from "../i18n";
import { usePageLink } from "./chat";
import styles from "./references.module.css";
import { sourceOf } from "./source";

interface Props {
  value: ChatRef;
  onRemove?: () => void;
}

function iconOf({ system, item }: ChatRef): IconName {
  if (item.endsWith("/")) return "folder";
  return item.includes("/") ? "file" : (sourceOf(system)?.icon ?? "link");
}

export function ReferenceChip({ value, onRemove }: Props) {
  const pageLink = usePageLink();
  const body = (
    <>
      <Icon name={iconOf(value)} size={13} />
      <span className={styles.name}>{value.name}</span>
      {value.place && <span className={styles.place}>{value.place}</span>}
      {value.quote && <span className={styles.quote}>{value.quote.replace(/\s+/g, " ")}</span>}
    </>
  );
  const title = [value.place, value.name].filter(Boolean).join(" / ") + (value.quote ? `\n${value.quote}` : "");
  return (
    <span className={styles.chip} title={title}>
      {value.href ? (
        <a className={styles.what} {...pageLink(value.href)}>
          {body}
        </a>
      ) : (
        <span className={styles.what}>{body}</span>
      )}
      {onRemove && (
        <button type="button" className={styles.remove} onClick={onRemove} aria-label={t("reference.remove", { name: value.name })}>
          <Icon name="x" size={12} />
        </button>
      )}
    </span>
  );
}
