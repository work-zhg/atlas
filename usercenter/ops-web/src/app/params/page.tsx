import { ParamsPage } from "@atlas/ops-ui";

import { app } from "@/ops";

export default function Page() {
  return <ParamsPage system={app.system} />;
}
