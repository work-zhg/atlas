import { dynamicSegment } from "@atlas/site";

const segment = dynamicSegment("/chat/[threadId]");
export const generateStaticParams = segment.params;
export default segment.Layout;
