/** 人和数字员工的头像：同一个人在哪个应用里都是同一个字、同一个颜色。 */
import { Icon } from "./icon";
import styles from "./ui.module.css";

const COLORS = ["#6366f1", "#0ea5e9", "#f59e0b", "#10b981", "#ec4899", "#8b5cf6", "#14b8a6", "#ef4444"];
const DIGITAL_COLOR = "#0ea5e9";

/** 按文字定一个颜色：同样的字总是同样的颜色 */
export function colorOf(text: string): string {
  const sum = [...text].reduce((total, c) => total + c.charCodeAt(0), 0);
  return COLORS[sum % COLORS.length]!;
}

/** 头像上的字：中文名取最后一个字（「王小明」→「明」），英文名取首字母 */
export function avatarText(name: string): string {
  const s = name.trim();
  if (/^[\x00-\x7f]*$/.test(s)) return s.charAt(0).toUpperCase() || "?";
  return [...s].at(-1)!;
}

/** 人是圆的，数字员工是方的机器人 */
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
