import { locale } from "@atlas/web-core";

function named(zone: string, timeZoneName: "longOffset" | "long"): string {
  const parts = new Intl.DateTimeFormat(locale(), { timeZone: zone, timeZoneName }).formatToParts();
  return parts.find((p) => p.type === "timeZoneName")?.value ?? "";
}

export function timezoneLabel(zone: string): string {
  const offset = named(zone, "longOffset").replace("GMT", "UTC");
  return `${offset === "UTC" ? "UTC+00:00" : offset} · ${named(zone, "long")} · ${zone}`;
}

export function timezoneOptions(current: string): { value: string; label: string }[] {
  const zones = new Set([current, ...Intl.supportedValuesOf("timeZone")]);
  return [...zones].map((zone) => ({ value: zone, label: timezoneLabel(zone) })).sort((a, b) => a.label.localeCompare(b.label));
}
