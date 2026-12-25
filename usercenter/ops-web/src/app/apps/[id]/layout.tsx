import { dynamicSegment } from "@atlas/site";

const segment = dynamicSegment("/apps/[id]");
export const generateStaticParams = segment.params;
export default segment.Layout;
