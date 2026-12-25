import { dynamicSegment } from "@atlas/site";

const segment = dynamicSegment("/files/[threadId]");
export const generateStaticParams = segment.params;
export default segment.Layout;
