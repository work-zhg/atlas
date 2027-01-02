import { dynamicSegment } from "@atlas/site";

const segment = dynamicSegment("/skills/upload/[slug]");
export const generateStaticParams = segment.params;
export default segment.Layout;
