import { dynamicSegment } from "@atlas/site";

const segment = dynamicSegment("/knowledge/sets/[setId]");
export const generateStaticParams = segment.params;
export default segment.Layout;
