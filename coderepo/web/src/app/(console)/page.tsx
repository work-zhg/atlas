"use client";

/** 首页：有实例就进第一个的项目页；一个都没有时说明怎么接入。 */
import { Button, Spin } from "antd";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { ErrorBox } from "@/components/common";
import { ConnectModal } from "@/components/ConnectModal";
import { Icon } from "@/components/Icon";
import { useInstances, useMe } from "@/lib/session";

export default function Home() {
  const router = useRouter();
  const { data: me } = useMe();
  const { data: instances, error, isLoading } = useInstances();
  const [connecting, setConnecting] = useState(false);
  const first = instances?.[0];

  useEffect(() => {
    if (first) router.replace(`/i/${first.instance_uuid}/projects`);
  }, [first, router]);

  if (error) return <ErrorBox error={error} />;
  if (isLoading || first) return <Spin style={{ display: "block", marginTop: 120 }} />;
  return (
    <div className="cr-empty">
      <Icon name="server" size={36} style={{ color: "var(--fg-4)" }} />
      <h2>还没有接入代码托管实例</h2>
      <p className="cr-sm">接入公司 GitLab、GitHub 组织或 Gitea 后，就能在这里管理账号、公钥和项目权限</p>
      {me?.can_connect ? (
        <Button type="primary" onClick={() => setConnecting(true)}>
          接入实例
        </Button>
      ) : (
        <p className="cr-sm">请联系管理员接入（要「代码仓库实例」全部读写）</p>
      )}
      <ConnectModal
        open={connecting}
        onClose={() => setConnecting(false)}
        onConnected={(id) => router.push(`/i/${id}/projects`)}
      />
    </div>
  );
}
