import { dynamicSegment } from "@atlas/site";

const segment = dynamicSegment("/digital/[id]");
export const generateStaticParams = segment.params;
export default segment.Layout;
