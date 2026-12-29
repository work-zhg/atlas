import { t } from "../i18n";
import styles from "./references.module.css";
import type { ChangedFile } from "./source";

const WORDS: Partial<Record<ChangedFile["change"], string>> = { added: t("change.added"), deleted: t("change.deleted"), renamed: t("change.renamed") };

export function Marks({ file: { change, added, removed } }: { file: ChangedFile }) {
  return (
    <span className={styles.marks}>
      {WORDS[change] && <span>{WORDS[change]}</span>}
      {added > 0 && <span className={styles.plus}>+{added}</span>}
      {removed > 0 && <span className={styles.minus}>−{removed}</span>}
    </span>
  );
}
