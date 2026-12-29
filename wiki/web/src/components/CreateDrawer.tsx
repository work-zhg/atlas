"use client";

import { errorText, FormDrawer } from "@atlas/ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { App, Form } from "antd";
import { useRouter } from "next/navigation";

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
  { value: "new", title: "新建仓库", note: "在平台 Git 服务中创建" },
  { value: "existing", title: "已有仓库", note: "使用已接入的代码仓库" },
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
    <FormDrawer title="新建项目" okText="创建" busy={create.isPending} disabled={unusable} onClose={onClose} onSubmit={form.submit}>
      <Form form={form} layout="vertical" initialValues={EMPTY} onFinish={(fields) => create.mutate(fields)}>
        <ProjectFieldItems />
        <Form.Item name="source" label="仓库">
          <Choice label="仓库" options={SOURCES} />
        </Form.Item>
        {existing && (
          <Form.Item name="repo" label="选择仓库" rules={[{ required: true, message: "请选择仓库" }]}>
            <RepoPicker visibility={visibility} />
          </Form.Item>
        )}
      </Form>
    </FormDrawer>
  );
}
