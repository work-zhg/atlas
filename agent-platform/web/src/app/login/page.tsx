"use client";

import { loginUrl } from "@atlas/web-core";
import { Spin } from "antd";
import { useEffect } from "react";

import { BASE_PATH } from "@/lib/http";

export default function LoginPage() {
  useEffect(() => {
    const next = new URLSearchParams(window.location.search).get("next");
    const target = next && next.startsWith("/") && !next.startsWith("//") ? next : "/chat";
    window.location.replace(loginUrl(`${BASE_PATH}${target}`));
  }, []);
  return <Spin style={{ display: "block", margin: "120px auto" }} />;
}
