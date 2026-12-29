import { errorText } from "@atlas/ui";
import { ApiError, chatDraftUrl, type ChatRef } from "@atlas/web-core";
import { useQueryClient } from "@tanstack/react-query";
import { App } from "antd";
import { useRouter } from "next/navigation";
import { createElement, useCallback } from "react";

import { t } from "@/i18n";
import { api } from "./api";
import { useRefresh } from "./hooks";
import { baseOf, fileHref, folderOf } from "./paths";
import type { Done, Project } from "./types";

const UNDO_SECONDS = 8;
const BASE = process.env.NEXT_PUBLIC_BASE_PATH ?? "";

export function wikiRef(project: Pick<Project, "id" | "name">, path?: string, quote?: string): ChatRef {
  const href = BASE + fileHref(project.id, path);
  if (!path) return { system: "wiki", item: project.id, name: project.name, href };
  const place = [project.name, folderOf(path)].filter(Boolean).join(" / ");
  return { system: "wiki", item: `${project.id}/${path}`, name: baseOf(path), place, href, quote };
}

export function openChat(refs: ChatRef[], text?: string): void {
  window.location.assign(chatDraftUrl({ refs, text }));
}

export function useRemoveProject(project: Project) {
  const { message, modal } = App.useApp();
  const router = useRouter();
  const qc = useQueryClient();
  const missing = project.status === "missing";
  return () =>
    modal.confirm({
      title: t("member.confirmRemove", { name: project.name }),
      content: missing ? t("project.removeUnreachable") : t("project.removeEffect"),
      okText: t("common.remove"),
      okButtonProps: { danger: true },
      onOk: async () => {
        try {
          await api.del(`/projects/${project.id}`);
          await qc.invalidateQueries({ queryKey: ["projects"] });
          message.success(t("common.removed"));
          router.push("/");
        } catch (e) {
          message.error(errorText(e));
        }
      },
    });
}

interface Later {
  commit_id: string;
  title: string;
  author: string;
}

export function useRevert(project: string) {
  const { message, modal } = App.useApp();
  const refresh = useRefresh(project);
  return useCallback(
    async (commit: string, done = t("common.undone")): Promise<Done | null> => {
      try {
        const made = await api.post(`/projects/${project}/commits/${commit}/revert`);
        await refresh();
        message.success(done);
        return made;
      } catch (e) {
        const later = e instanceof ApiError && e.code === "REVERT_BLOCKED" ? (e.details.blocked_by as Later[] | undefined) : undefined;
        if (later?.length)
          modal.warning({
            title: errorText(e),
            content: createElement("ul", { style: { margin: 0, paddingLeft: 18 } }, ...later.map((x) => createElement("li", { key: x.commit_id }, t("chat.fileBy", { title: x.title, author: x.author })))),
          });
        else message.error(errorText(e));
        return null;
      }
    },
    [project, refresh, message, modal],
  );
}

export function useAnnounce(project: string, onReverted: () => void) {
  const { message } = App.useApp();
  const revert = useRevert(project);
  return useCallback(
    (text: string, { commit }: Done) => {
      const key = `undo-${commit}`;
      const undo = async () => {
        message.destroy(key);
        if (await revert(commit)) onReverted();
      };
      message.open({ key, type: "success", duration: UNDO_SECONDS, content: createElement("span", null, `${text}　`, createElement("a", { onClick: () => void undo() }, t("common.undo"))) });
    },
    [message, revert, onReverted],
  );
}
