import { useLocalSearchParams } from "expo-router";

import { Workspace } from "@/features/workspace/Workspace";

export default function FolderRoute() {
  const { dir } = useLocalSearchParams<{ dir: string }>();
  return <Workspace dir={dir ?? ""} />;
}
