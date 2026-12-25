import { dynamicSegment } from "@atlas/site";
import type { ReactNode } from "react";

import { InstanceFrame } from "@/components/InstanceFrame";

const segment = dynamicSegment("/i/[instance]");
export const generateStaticParams = segment.params;

export default function Layout({ children }: { children: ReactNode }) {
  return (
    <segment.Layout>
      <InstanceFrame>{children}</InstanceFrame>
    </segment.Layout>
  );
}
