import type { CreateFromView } from "@atlas/views-ui";
import { useRouter } from "next/navigation";

import { t } from "@/i18n";

import { useRules } from "./hooks";
import { useRoom } from "./room";

export function useCreateRule(): CreateFromView {
  const router = useRouter();
  const { data } = useRules({}, 1);
  const { full } = useRoom(data?.used);
  return { label: t("rule.new"), hint: full, run: (view) => router.push(`/rules/new?view=${encodeURIComponent(view)}`) };
}
