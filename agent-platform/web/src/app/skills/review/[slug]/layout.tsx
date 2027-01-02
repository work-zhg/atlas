import { dynamicSegment } from "@atlas/site";

const segment = dynamicSegment("/skills/review/[slug]");
export const generateStaticParams = segment.params;
export default segment.Layout;
