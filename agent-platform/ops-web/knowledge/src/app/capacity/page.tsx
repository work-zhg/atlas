import { CapacityPage } from "@atlas/ops-ui";

import { app } from "@/ops";

export default function Page() {
  return <CapacityPage system={app.system} />;
}
