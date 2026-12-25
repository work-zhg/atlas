import { dynamicSegment } from "@atlas/site";

const segment = dynamicSegment("/knowledge/[datasetId]/documents/[documentId]");
export const generateStaticParams = segment.params;
export default segment.Layout;
