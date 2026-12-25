"use client";


import { usePathParams } from "@atlas/site";
import { DatasetPage } from "@/features/knowledge/DatasetPage";

export default function Page() {
  const { datasetId } = usePathParams("/knowledge/[datasetId]");
  return <DatasetPage datasetId={datasetId} />;
}
