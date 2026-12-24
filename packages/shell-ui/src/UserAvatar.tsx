/**
 * 顶栏「我」的头像：各应用同一个样子（产品走查 2026-12-17 #12）。原来 Atlas 是紫色「员」、
 * 报表是按名字取色的红色「管」，同一个人在不同应用里认不出是自己。
 *
 * 字和别处的头像一样取；颜色用平台主色，不按名字变。
 */
import { avatarText } from "@atlas/ui";

const COLOR = "#4f46e5";

export function UserAvatar({ name, size = 30 }: { name: string; size?: number }) {
  return (
    <span
      aria-hidden
      style={{
        display: "inline-grid",
        placeItems: "center",
        flex: "none",
        width: size,
        height: size,
        borderRadius: "50%",
        background: COLOR,
        color: "#fff",
        fontSize: Math.round(size * 0.42),
        fontWeight: 650,
        lineHeight: 1,
        userSelect: "none",
      }}
    >
      {name.trim() ? avatarText(name) : "我"}
    </span>
  );
}
