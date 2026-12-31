import type { CreateFromView } from "@atlas/views-ui";
import { useRouter } from "next/navigation";

import { t } from "@/i18n";

export function useCreateDataset(): CreateFromView {
  const router = useRouter();
  return { label: t("dataset.new"), run: (view) => router.push(`/datasets/new?view=${encodeURIComponent(view)}`) };
}
