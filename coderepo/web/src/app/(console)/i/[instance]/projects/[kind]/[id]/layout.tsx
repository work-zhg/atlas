import { dynamicSegment } from "@atlas/site";

const segment = dynamicSegment("/i/[instance]/projects/[kind]/[id]");
export const generateStaticParams = segment.params;
export default segment.Layout;
