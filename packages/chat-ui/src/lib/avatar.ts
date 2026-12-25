const GRADIENTS: Record<string, string> = {
  analyst: "linear-gradient(135deg,#0EA5E9,#2563EB)",
  review: "linear-gradient(135deg,#8B5CF6,#6366F1)",
  research: "linear-gradient(135deg,#F59E0B,#EA580C)",
  sre: "linear-gradient(135deg,#EF4444,#BE123C)",
  doc: "linear-gradient(135deg,#10B981,#059669)",
  general: "linear-gradient(135deg,#6366F1,#4F46E5)",
  coder: "linear-gradient(135deg,#38BDF8,#0284C7)",
  support: "linear-gradient(135deg,#34D399,#059669)",
  writer: "linear-gradient(135deg,#FBBF24,#D97706)",
};

export const AVATAR_KEYS = Object.keys(GRADIENTS);

const PALETTE = Object.values(GRADIENTS);

export function avatarBackground(key: string, seed?: string): string {
  if (key !== "general" && GRADIENTS[key]) return GRADIENTS[key]!;
  if (!seed) return GRADIENTS.general!;
  let h = 0;
  for (const ch of seed) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return PALETTE[h % PALETTE.length]!;
}

export function avatarLetter(name: string): string {
  const ch = name.trim().charAt(0);
  return ch ? ch.toUpperCase() : "?";
}
