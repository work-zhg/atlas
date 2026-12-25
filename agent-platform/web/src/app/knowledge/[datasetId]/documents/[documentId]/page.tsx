"use client";


import { usePathParams } from "@atlas/site";
import { DocumentPage } from "@/features/knowledge/DocumentPage";

export default function Page() {
  const { datasetId, documentId } = usePathParams("/knowledge/[datasetId]/documents/[documentId]");
  return <DocumentPage datasetId={datasetId} documentId={documentId} />;
}
