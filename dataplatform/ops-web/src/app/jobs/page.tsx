import { JobsPage } from "@atlas/ops-ui";

import { app } from "@/ops";

export default function Page() {
  return <JobsPage system={app.system} />;
}
