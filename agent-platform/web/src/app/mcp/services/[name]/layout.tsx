import { dynamicSegment } from "@atlas/site";

const segment = dynamicSegment("/mcp/services/[name]");
export const generateStaticParams = segment.params;
export default segment.Layout;
