import { dynamicSegment } from "@atlas/site";

const segment = dynamicSegment("/rules/[id]");
export const generateStaticParams = segment.params;
export default segment.Layout;
