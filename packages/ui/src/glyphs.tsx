/** 共享组件自己要用的几个图标。各应用的图标在各自的 Icon.tsx。 */
import type { ReactNode } from "react";

function svg(size: number, children: ReactNode) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      {children}
    </svg>
  );
}

export const SearchGlyph = () =>
  svg(
    14,
    <>
      <circle cx="11" cy="11" r="7" />
      <path d="m20 20-3.5-3.5" />
    </>,
  );

export const BackGlyph = () => svg(16, <path d="m15 18-6-6 6-6" />);

export const MoreGlyph = () =>
  svg(
    16,
    <>
      <circle cx="5" cy="12" r="1" />
      <circle cx="12" cy="12" r="1" />
      <circle cx="19" cy="12" r="1" />
    </>,
  );
