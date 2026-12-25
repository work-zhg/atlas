import { dynamicSegment } from "@atlas/site";

const segment = dynamicSegment("/dashboards/[id]");
export const generateStaticParams = segment.params;
export default segment.Layout;
