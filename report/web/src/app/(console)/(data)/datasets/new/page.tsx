"use client";

import { ErrorBox, PageHead } from "@atlas/ui";
import { useViews } from "@atlas/views-ui";
import { Spin } from "antd";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { DatasetEditor } from "@/components/DatasetEditor";
import { NeedRole, Refused } from "@/components/Refused";
import { t } from "@/i18n";
import { ENDPOINT } from "@/lib/api";
import { firstOrigin, startOf } from "@/lib/dataset";
import { usePlaces } from "@/lib/places";

const LIST = "/datasets";

export default function Page() {
  return (
    <NeedRole title={t("dataset.new")} back={LIST}>
      <Suspense>
        <NewDataset />
      </Suspense>
    </NeedRole>
  );
}

function NewDataset() {
  const wanted = useSearchParams().get("view");
  const { places, error, retry } = usePlaces();
  const { data: views } = useViews(ENDPOINT);
  if (error) {
    return (
      <>
        <PageHead back={LIST} title={t("dataset.new")} />
        <ErrorBox error={error} onRetry={retry} />
      </>
    );
  }
  if (!places) return <Spin style={{ display: "block", marginTop: 120 }} />;
  const origin = firstOrigin(places);
  if (!origin) {
    const owners = views?.data.find((v) => v.owners.length)?.owners;
    const why = !views?.data.length ? t("dataset.noPlace") : owners ? t("dataset.noPlaceAsk", { owners: owners.join(t("common.listSeparator")) }) : t("dataset.noPlaceAdmin");
    return <Refused back={LIST} title={t("dataset.new")} why={why} />;
  }
  return <DatasetEditor dataset={null} start={startOf(origin, places, wanted)} places={places} />;
}
