import { errorText } from "@atlas/ui";
import { App as AntdApp } from "antd";
import { useRouter } from "next/navigation";

import { useDraftActions } from "@/api/skill-app";
import { t } from "@/i18n";

const MINE = "/skills/mine";

export function useDropDraft(slug: string, isPublished: boolean) {
  const router = useRouter();
  const { modal, message } = AntdApp.useApp();
  const { discard } = useDraftActions(slug);
  const ask = () =>
    modal.confirm({
      title: t("draft.deleteOf", { name: slug }),
      content: isPublished ? t("draft.deleteKeepsPublished") : t("draft.deleteWarning"),
      okText: t("common.delete"),
      okButtonProps: { danger: true },
      cancelText: t("common.cancel"),
      onOk: () =>
        discard.mutateAsync().then(
          () => {
            message.success(t("draft.deleted"));
            router.push(MINE);
          },
          (e: Error) => void message.error(errorText(e)),
        ),
    });
  return { ask, isGone: discard.isPending || discard.isSuccess };
}
