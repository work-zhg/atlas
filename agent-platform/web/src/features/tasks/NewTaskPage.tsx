"use client";

import { EmptyState, ErrorBox } from "@atlas/ui";
import { Button, Skeleton } from "antd";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";

import { useTaskTemplates } from "@/api/scheduled-tasks";
import { PageFrame } from "@/components/PageFrame";
import { t } from "@/i18n";

import { fromPrefill, fromTemplate } from "./form";
import { handedOver, type TaskPrefill } from "./handover";
import { TaskEditor } from "./TaskEditor";
import { TemplatePicker } from "./TemplatePicker";

function FromTemplate({ id }: { id: string | null }) {
  const router = useRouter();
  const templatesQ = useTaskTemplates(id !== null);
  const [picking, setPicking] = useState(false);
  if (id !== null && !templatesQ.data) {
    return (
      <PageFrame>
        {templatesQ.isPending ? (
          <Skeleton active paragraph={{ rows: 10 }} />
        ) : (
          <ErrorBox error={templatesQ.error} onRetry={() => void templatesQ.refetch()} />
        )}
      </PageFrame>
    );
  }
  const template = templatesQ.data?.find((one) => one.id === id);
  return (
    <>
      <TaskEditor
        key={id}
        start={fromTemplate(template)}
        actsForMe={template?.acts_for_me}
        headExtra={
          <Button size="small" type="link" onClick={() => setPicking(true)}>
            {t("task.changeTemplate")}
          </Button>
        }
      />
      {picking && <TemplatePicker onClose={() => setPicking(false)} onPick={(next) => router.replace(`/tasks/new?template=${next}`)} />}
    </>
  );
}

function FromDraft({ id }: { id: string }) {
  const [draft, setDraft] = useState<TaskPrefill | null>();
  useEffect(() => setDraft(handedOver(id)), [id]);
  if (draft === undefined) return null;
  if (draft) return <TaskEditor key={id} start={fromPrefill(draft)} draftId={id} />;
  return (
    <PageFrame>
      <EmptyState action={<Link href="/tasks">{t("task.title")}</Link>}>{t("task.draftGone")}</EmptyState>
    </PageFrame>
  );
}

export function NewTaskPage() {
  const params = useSearchParams();
  const draft = params.get("draft");
  return draft ? <FromDraft id={draft} /> : <FromTemplate id={params.get("template")} />;
}
