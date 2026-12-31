const MOST_DIGITS = 4;

export function amount(value: number, unit = ""): string {
  const said = value.toLocaleString("en-US", { maximumFractionDigits: MOST_DIGITS });
  const text = said === "-0" ? "0" : said;
  if (!unit) return text;
  return unit === "%" ? `${text}%` : `${text} ${unit}`;
}

export const monthDay = (day: string) => day.slice(5);
