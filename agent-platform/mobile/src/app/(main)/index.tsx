import { useLocalSearchParams, useRouter } from "expo-router";

import { Home } from "@/features/home/Home";

export default function HomeRoute() {
  const { dir } = useLocalSearchParams<{ dir?: string }>();
  const router = useRouter();
  return <Home dir={dir ?? ""} onDropDir={() => router.setParams({ dir: undefined })} />;
}
