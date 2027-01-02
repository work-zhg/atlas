import { dynamicSegment } from "@atlas/site";

const segment = dynamicSegment("/skills/improve/[slug]");
export const generateStaticParams = segment.params;
export default segment.Layout;
