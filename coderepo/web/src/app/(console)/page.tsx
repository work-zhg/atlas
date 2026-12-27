"use client";

import { ErrorBox, Icon } from "@atlas/ui";
import { Button, Spin } from "antd";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { ConnectModal } from "@/components/ConnectModal";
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
        <p className="cr-sm">
          接入实例要有「全部代码仓库实例」的读写权限。企业管理员可以到<a href="/uc-ui/perm/data">用户中心的「权限」→「数据」</a>
          里授权，也可以给自己加；其他人请联系企业管理员
        </p>
      )}
      <ConnectModal
        open={connecting}
        onClose={() => setConnecting(false)}
        onConnected={(id) => router.push(`/i/${id}/projects`)}
      />
    </div>
  );
}
