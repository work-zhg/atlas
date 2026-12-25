import { dynamicSegment } from "@atlas/site";

const segment = dynamicSegment("/knowledge/[datasetId]");
export const generateStaticParams = segment.params;
export default segment.Layout;
