"use client";

import { ErrorBox, Icon, Rich } from "@atlas/ui";
import { Button, Spin } from "antd";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { t } from "@/i18n";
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
      <h2>{t("instance.none")}</h2>
      <p className="cr-sm">{t("instance.about")}</p>
      {me?.can_connect ? (
        <Button type="primary" onClick={() => setConnecting(true)}>
          {t("instance.connect")}
        </Button>
      ) : (
        <p className="cr-sm">
          <Rich>{t.rich("instance.needAccess", { a: (said) => <a href="/uc-ui/perm/data">{said}</a> })}</Rich>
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
