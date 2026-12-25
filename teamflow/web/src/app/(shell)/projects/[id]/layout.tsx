import { dynamicSegment } from "@atlas/site";

const segment = dynamicSegment("/projects/[id]");
export const generateStaticParams = segment.params;
export default segment.Layout;
