import { dynamicSegment } from "@atlas/site";

const segment = dynamicSegment("/editor/[dashboard]/[chart]");
export const generateStaticParams = segment.params;
export default segment.Layout;
