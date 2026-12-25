import { Icon } from "./icon";
import styles from "./ui.module.css";

const COLORS = ["#6366f1", "#0ea5e9", "#f59e0b", "#10b981", "#ec4899", "#8b5cf6", "#14b8a6", "#ef4444"];
const DIGITAL_COLOR = "#0ea5e9";

export function colorOf(text: string): string {
  const sum = [...text].reduce((total, c) => total + c.charCodeAt(0), 0);
  return COLORS[sum % COLORS.length]!;
}

export function avatarText(name: string): string {
  const s = name.trim();
  if (/^[\x00-\x7f]*$/.test(s)) return s.charAt(0).toUpperCase() || "?";
  return [...s].at(-1)!;
}

export function PersonAvatar({ name, size = 30, digital = false }: { name: string; size?: number; digital?: boolean }) {
  return (
    <span
      className={styles.avatar}
      style={{
        width: size,
        height: size,
        fontSize: Math.round(size * 0.44),
        borderRadius: digital ? Math.round(size * 0.28) : "50%",
        background: digital ? DIGITAL_COLOR : colorOf(name),
      }}
      aria-hidden
    >
      {digital ? <Icon name="bot" size={Math.round(size * 0.58)} /> : avatarText(name)}
    </span>
  );
}
