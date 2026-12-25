import { dynamicSegment } from "@atlas/site";

const segment = dynamicSegment("/flows/[id]/n/[node]");
export const generateStaticParams = segment.params;
export default segment.Layout;
