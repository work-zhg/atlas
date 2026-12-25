import { dynamicSegment } from "@atlas/site";

const segment = dynamicSegment("/keys/[id]");
export const generateStaticParams = segment.params;
export default segment.Layout;
