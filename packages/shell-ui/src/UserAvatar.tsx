import { avatarText } from "@atlas/ui";

import { t } from "./i18n";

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
      {name.trim() ? avatarText(name) : t("user.unnamed")}
    </span>
  );
}
