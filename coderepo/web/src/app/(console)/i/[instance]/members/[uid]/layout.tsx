import { dynamicSegment } from "@atlas/site";

const segment = dynamicSegment("/i/[instance]/members/[uid]");
export const generateStaticParams = segment.params;
export default segment.Layout;
