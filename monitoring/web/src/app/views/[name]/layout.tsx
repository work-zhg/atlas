import { dynamicSegment } from "@atlas/site";

const segment = dynamicSegment("/views/[name]");
export const generateStaticParams = segment.params;
export default segment.Layout;
