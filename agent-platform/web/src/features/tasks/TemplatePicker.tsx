"use client";

import { ErrorBox } from "@atlas/ui";
import { Modal, Skeleton } from "antd";
import { useRouter } from "next/navigation";

import { type TaskTemplate, useTaskTemplates } from "@/api/scheduled-tasks";
import agents from "@/features/agents/agents.module.css";
import { t } from "@/i18n";

import { ruleText } from "./rule";
import styles from "./tasks.module.css";

function grouped(templates: TaskTemplate[]): [string, TaskTemplate[]][] {
  const groups = new Map<string, TaskTemplate[]>();
  for (const one of templates) groups.set(one.group, [...(groups.get(one.group) ?? []), one]);
  return [...groups];
}

export function TemplatePicker({ onClose, onPick }: { onClose: () => void; onPick?: (id: string) => void }) {
  const router = useRouter();
  const templatesQ = useTaskTemplates();
  const pick = (id: string) => {
    onClose();
    if (onPick) onPick(id);
    else router.push(`/tasks/new?template=${id}`);
  };
  return (
    <Modal open title={t("task.chooseTemplate")} width={680} footer={null} onCancel={onClose}>
      {templatesQ.isPending && <Skeleton active paragraph={{ rows: 6 }} />}
      <ErrorBox error={templatesQ.error} onRetry={() => void templatesQ.refetch()} />
      {grouped(templatesQ.data ?? []).map(([group, list]) => (
        <section key={group} className={styles.templates} aria-label={group}>
          <h4>{group}</h4>
          <div>
            {list.map((one) => (
              <button key={one.id} type="button" className={agents.template} onClick={() => pick(one.id)}>
                <span>
                  <b>{one.name}</b>
                  <span className={styles.templateNote}>{one.description}</span>
                  <span className={styles.templateRule}>{ruleText(one.time)}</span>
                </span>
              </button>
            ))}
          </div>
        </section>
      ))}
    </Modal>
  );
}
