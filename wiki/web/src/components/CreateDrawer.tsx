"use client";

import { errorText, FormDrawer } from "@atlas/ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { App, Form } from "antd";
import { useRouter } from "next/navigation";

import { t } from "@/i18n";
import { api } from "@/lib/api";
import { type RepoRef, useRepoPreview } from "@/lib/hooks";
import { fileHref } from "@/lib/paths";

import { Choice } from "./bits";
import { ProjectFieldItems, type ProjectFields } from "./ProjectForm";
import { refusalOf, RepoPicker } from "./RepoPicker";

type Source = "new" | "existing";

interface Fields extends ProjectFields {
  source: Source;
  repo?: RepoRef;
}

const EMPTY: Fields = { name: "", description: "", visibility: "public", source: "new" };
const SOURCES: { value: Source; title: string; note: string }[] = [
  { value: "new", title: t("repo.new"), note: t("repo.newNote") },
  { value: "existing", title: t("repo.existing"), note: t("repo.existingNote") },
];

export function CreateDrawer({ onClose }: { onClose: () => void }) {
  const { message } = App.useApp();
  const router = useRouter();
  const qc = useQueryClient();
  const [form] = Form.useForm<Fields>();
  const visibility = Form.useWatch("visibility", form) ?? EMPTY.visibility;
  const existing = Form.useWatch("source", form) === "existing";
  const repo = Form.useWatch("repo", form);
  const preview = useRepoPreview((existing && repo) || null);
  const unusable = existing && !!repo && (!preview.data || refusalOf(preview.data, visibility) !== null);
  const create = useMutation({
    mutationFn: ({ source, repo, ...fields }: Fields) => api.post("/projects", { ...fields, repo: source === "existing" ? repo : undefined }),
    onSuccess: (made) => {
      void qc.invalidateQueries({ queryKey: ["projects"] });
      router.push(fileHref(made.id));
    },
    onError: (e) => message.error(errorText(e)),
  });
  return (
    <FormDrawer title={t("project.new")} okText={t("common.create")} busy={create.isPending} disabled={unusable} onClose={onClose} onSubmit={form.submit}>
      <Form form={form} layout="vertical" initialValues={EMPTY} onFinish={(fields) => create.mutate(fields)}>
        <ProjectFieldItems />
        <Form.Item name="source" label={t("repo.repo")}>
          <Choice label={t("repo.repo")} options={SOURCES} />
        </Form.Item>
        {existing && (
          <Form.Item name="repo" label={t("repo.choose")} rules={[{ required: true, message: t("repo.enter") }]}>
            <RepoPicker visibility={visibility} />
          </Form.Item>
        )}
      </Form>
    </FormDrawer>
  );
}
