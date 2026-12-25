import { dynamicSegment } from "@atlas/site";

const segment = dynamicSegment("/flows/[id]");
export const generateStaticParams = segment.params;
export default segment.Layout;
