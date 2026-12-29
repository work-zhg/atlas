"use client";

import { Icon } from "@atlas/ui";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { t } from "@/i18n";
import { ownerHref, useCredentialOwners } from "@/api/credentials";
import styles from "@/components/shell/shell.module.css";

export function CredentialNav() {
  const pathname = usePathname();
  const { data } = useCredentialOwners();
  if (!data) return null;
  return (
    <div className={styles.siderTop} style={{ paddingTop: 0 }}>
      <div className={`${styles.histGroup} ${styles.label}`}>{t("credential.ownedEmployees")}</div>
      {data.agents.length === 0 && (
        <div className={`${styles.histGroup} ${styles.label}`} style={{ paddingTop: 0 }}>
          {t("credential.noOwnedEmployees")}
        </div>
      )}
      {data.agents.map((a) => {
        const href = ownerHref(a.ref);
        return (
          <Link
            key={a.ref}
            href={href}
            className={styles.item}
            aria-current={pathname === href ? "page" : undefined}
            title={a.name}
          >
            <Icon name="bot" size={16} />
            <span className={styles.label} style={{ overflow: "hidden", textOverflow: "ellipsis" }}>
              {a.name}
            </span>
          </Link>
        );
      })}
      {data.shared.can_manage && (
        <>
          <div className={`${styles.histGroup} ${styles.label}`}>{t("credential.sharedMark")}</div>
          <Link
            href="/credentials/shared"
            className={styles.item}
            aria-current={pathname === "/credentials/shared" ? "page" : undefined}
            title={t("credential.shared")}
          >
            <Icon name="users" size={16} />
            <span className={styles.label}>{t("credential.shared")}</span>
          </Link>
        </>
      )}
    </div>
  );
}
