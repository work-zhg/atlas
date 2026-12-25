"use client";

import { ErrorBox } from "@atlas/ui";
import { Result, Spin } from "antd";
import { useEffect, type ReactNode } from "react";

import { ApiError, loginUrl, logout } from "@atlas/web-core";

import { Frame, type NavLink } from "./frame";
import { opsUrl, OPSCENTER } from "./links";
import { access, useMe, useSystems } from "./session";
import type { Me, SystemInfo } from "./types";

const waiting = <Spin style={{ display: "block", marginTop: 120 }} />;

export function OperatorGate({ children }: { children: (me: Me, systems: SystemInfo[]) => ReactNode }) {
  const { data: me, error } = useMe();
  const systems = useSystems(!!me);
  const unauth = error instanceof ApiError && error.status === 401;

  useEffect(() => {
    if (unauth) window.location.assign(loginUrl());
  }, [unauth]);

  if (error instanceof ApiError && error.code === "NOT_OPERATOR") {
    return (
      <Result
        status="403"
        title="你还没有开通运营中心"
        subTitle="这里只对平台运营人员开放，需要的话请联系平台管理员"
        extra={<a onClick={() => void logout()}>换个账号登录</a>}
      />
    );
  }
  if (!unauth && (error || systems.error)) return <ErrorBox error={error ?? systems.error} />;
  if (!me || !systems.data) return waiting;
  return children(me, systems.data);
}

export interface OpsApp {
  system: string;
  title: string;
  nav: NavLink[];
}

export function ServiceConsole({ app, side, children }: { app: OpsApp; side?: ReactNode; children: ReactNode }) {
  return (
    <OperatorGate>
      {(me, systems) => {
        const system = systems.find((s) => s.code === app.system);
        const back = <a href={opsUrl(OPSCENTER)}>回运营中心</a>;
        if (!system) return <Result status="404" title={`这套环境没有部署「${app.title}」`} extra={back} />;
        if (!access(me, systems).read(system.module))
          return <Result status="403" title={`你没有${app.title}的权限`} subTitle={`请找系统租户的管理员，在用户中心授「${system.name}运营」`} extra={back} />;
        return (
          <Frame me={me} system={app.system} title={app.title} items={app.nav} side={side}>
            {children}
          </Frame>
        );
      }}
    </OperatorGate>
  );
}
