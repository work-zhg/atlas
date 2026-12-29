"use client";

import { PageHead } from "@atlas/ui";
import { JobsPanel } from "@atlas/jobs-ui";

import { t } from "@/i18n";
import { Page } from "@/components/ui";
import { API_ROOT } from "@/lib/api";

const ENDPOINT = `${API_ROOT}/jobs`;

export default function JobsPage() {
  return (
    <Page>
      <PageHead title={t("job.title")} />
      <JobsPanel endpoint={ENDPOINT} />
    </Page>
  );
}
