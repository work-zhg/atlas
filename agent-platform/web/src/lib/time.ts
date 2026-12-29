import { dateTime } from "@atlas/ui";

export function toMinute(iso: string | null | undefined): string {
  return dateTime(iso).slice(0, 16);
}
