import { useLocalSearchParams } from "expo-router";

import { Conversation } from "@/features/chat/Conversation";

export default function ChatRoute() {
  const { threadId } = useLocalSearchParams<{ threadId: string }>();
  return <Conversation key={threadId} threadId={threadId} />;
}
