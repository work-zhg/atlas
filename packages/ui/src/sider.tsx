"use client";

import { usePathname } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { t } from "./i18n";
import { usePhone } from "./hooks";
import { Icon } from "./icon";
import styles from "./sider.module.css";

export interface Sider {
  min: boolean;
  phone: boolean;
  toggle: () => void;
  expand: () => void;
}

export function useSider(key: string, tight = false): Sider {
  const pathname = usePathname();
  const phone = usePhone();
  const [collapsed, setCollapsed] = useState(false);
  const [opened, setOpened] = useState(false);
  useEffect(() => setCollapsed(localStorage.getItem(key) === "1"), [key]);
  useEffect(() => setOpened(false), [pathname, phone]);

  const passing = phone || tight;
  const min = passing ? !opened : collapsed;
  const toggle = useCallback(() => {
    if (passing) return setOpened(min);
    localStorage.setItem(key, min ? "0" : "1");
    setCollapsed(!min);
  }, [key, min, passing]);
  const expand = useCallback(() => (passing ? setOpened(true) : setCollapsed(false)), [passing]);
  return { min, phone, toggle, expand };
}

export function SiderButton({ sider }: { sider: Sider }) {
  const label = sider.min ? t("common.expandMenu") : t("common.collapseMenu");
  return (
    <button type="button" className={styles.button} title={label} aria-label={label} aria-expanded={!sider.min} onClick={sider.toggle}>
      <Icon name="menu" size={18} />
    </button>
  );
}

export function SiderMask({ sider }: { sider: Sider }) {
  return sider.phone && !sider.min ? <div className={styles.mask} onClick={sider.toggle} /> : null;
}
