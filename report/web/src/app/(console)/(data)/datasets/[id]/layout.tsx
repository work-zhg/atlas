import { dynamicSegment } from "@atlas/site";

const segment = dynamicSegment("/datasets/[id]");
export const generateStaticParams = segment.params;
export default segment.Layout;
