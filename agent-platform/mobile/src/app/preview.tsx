import { useLocalSearchParams } from "expo-router";

import { Preview } from "@/features/files/Preview";

export default function PreviewRoute() {
  const { src, path } = useLocalSearchParams<{ src: string; path: string }>();
  return <Preview src={src} path={path} />;
}
