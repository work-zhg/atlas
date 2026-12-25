import { dynamicSegment } from "@atlas/site";

const segment = dynamicSegment("/browser/[threadId]");
export const generateStaticParams = segment.params;
export default segment.Layout;
