import { dynamicSegment } from "@atlas/site";

const segment = dynamicSegment("/bots/[id]");
export const generateStaticParams = segment.params;
export default segment.Layout;
