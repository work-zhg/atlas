import { dynamicSegment } from "@atlas/site";

const segment = dynamicSegment("/team/templates/[id]");
export const generateStaticParams = segment.params;
export default segment.Layout;
