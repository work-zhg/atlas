import { dynamicSegment } from "@atlas/site";

const segment = dynamicSegment("/credentials/agents/[agentId]");
export const generateStaticParams = segment.params;
export default segment.Layout;
