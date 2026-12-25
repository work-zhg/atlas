import { dynamicSegment } from "@atlas/site";

const segment = dynamicSegment("/tenants/[id]");
export const generateStaticParams = segment.params;
export default segment.Layout;
