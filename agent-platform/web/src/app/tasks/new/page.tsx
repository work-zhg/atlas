import { Suspense } from "react";

import { NewTaskPage } from "@/features/tasks/NewTaskPage";

export default function Page() {
  return (
    <Suspense>
      <NewTaskPage />
    </Suspense>
  );
}
