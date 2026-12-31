import { dynamicSegment } from "@atlas/site";

const segment = dynamicSegment("/tasks/[taskId]");
export const generateStaticParams = segment.params;
export default segment.Layout;
