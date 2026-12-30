const MOST_DIGITS = 4;

export function amount(value: number, unit: string, digits = 0): string {
  const said = value.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: Math.max(digits, MOST_DIGITS) });
  const text = Number(said.replaceAll(",", "")) === 0 ? said.replace("-", "") : said;
  if (!unit) return text;
  return unit === "%" ? `${text}%` : `${text} ${unit}`;
}

export const monthDay = (day: string) => day.slice(5);
