"use client";

import { useQueryClient } from "@tanstack/react-query";
import { Spin } from "antd";
import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { ApiError } from "@atlas/web-core";

import { t } from "@/i18n";
import { AuthCard, SetPasswordForm } from "@/components/auth/AuthCard";
import { authApi } from "@/lib/api";
import { goNext, useMe } from "@/lib/session";

export default function ChangePasswordPage() {
  const router = useRouter();
  const qc = useQueryClient();
  const { data: me, error } = useMe();
  useEffect(() => {
    if (error instanceof ApiError && error.status === 401) router.replace("/login");
  }, [error, router]);

  if (!me) return <Spin style={{ display: "block", marginTop: 120 }} />;
  return (
    <AuthCard>
      <SetPasswordForm
        me={me}
        submitText={t("password.setAndEnter")}
        onDone={() => {
          if (!goNext()) router.replace("/");
        }}
        onSwitchAccount={async () => {
          await authApi.post("/auth/logout").catch(() => undefined);
          qc.clear();
          router.replace("/login");
        }}
      />
    </AuthCard>
  );
}
