"use client";

/**
 * 凭据管理的左侧菜单（二级菜单就是主体）：「我的凭据」在 nav.ts 里；这里按接口列出我是所有者、
 * 以自己的身份运行的数字员工，和共享凭据（只有管理员看得到这一项：普通用户在「我的凭据」下面只读看）。
 */
import Link from "next/link";
import { usePathname } from "next/navigation";

import { ownerHref, useCredentialOwners } from "@/api/credentials";
import { Icon } from "@/components/Icon";
import styles from "@/components/shell/shell.module.css";

export function CredentialNav() {
  const pathname = usePathname();
  const { data } = useCredentialOwners();
  if (!data) return null;
  return (
    <div className={styles.siderTop} style={{ paddingTop: 0 }}>
      <div className={`${styles.histGroup} ${styles.label}`}>数字员工 · 我是所有者的</div>
      {data.agents.length === 0 && (
        <div className={`${styles.histGroup} ${styles.label}`} style={{ paddingTop: 0 }}>
          你还不是任何数字员工的所有者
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
          <div className={`${styles.histGroup} ${styles.label}`}>共享</div>
          <Link
            href="/credentials/shared"
            className={styles.item}
            aria-current={pathname === "/credentials/shared" ? "page" : undefined}
            title="共享凭据"
          >
            <Icon name="users" size={16} />
            <span className={styles.label}>共享凭据</span>
          </Link>
        </>
      )}
    </div>
  );
}
