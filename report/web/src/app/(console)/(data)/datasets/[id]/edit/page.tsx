"use client";

import { usePathParams } from "@atlas/site";
import { ErrorBox, PageHead } from "@atlas/ui";
import { Spin } from "antd";

import { DatasetEditor } from "@/components/DatasetEditor";
import { DatasetUnavailable } from "@/components/DatasetUnavailable";
import { Refused } from "@/components/Refused";
import { draftOf } from "@/lib/dataset";
import { useDatasetToEdit } from "@/lib/hooks";
import { usePlaces } from "@/lib/places";

export default function Page() {
  const { id } = usePathParams("/datasets/[id]");
  const { data: dataset, error: missing } = useDatasetToEdit(id);
  const { places, error, retry } = usePlaces(!!dataset && !dataset.locked);
  if (missing && !dataset) return <DatasetUnavailable error={missing} />;
  if (!dataset) return <Spin style={{ display: "block", marginTop: 120 }} />;
  const back = `/datasets/${id}`;
  if (dataset.locked) return <Refused back={back} title={dataset.name} why={dataset.locked} />;
  if (error) {
    return (
      <>
        <PageHead back={back} title={dataset.name} />
        <ErrorBox error={error} onRetry={retry} />
      </>
    );
  }
  if (!places) return <Spin style={{ display: "block", marginTop: 120 }} />;
  return <Editing key={`${id}:${dataset.version}`} dataset={dataset} places={places} />;
}

function Editing({ dataset, places }: { dataset: NonNullable<ReturnType<typeof useDatasetToEdit>["data"]>; places: NonNullable<ReturnType<typeof usePlaces>["places"]> }) {
  return <DatasetEditor dataset={dataset} start={draftOf(dataset)} places={places} />;
}
