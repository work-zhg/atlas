"use client";

import { Spin } from "antd";
import { useEffect } from "react";

import { loginUrl } from "@atlas/web-core";

import { BASE_PATH } from "@/lib/api";

export default function LoginPage() {
  useEffect(() => {
    window.location.replace(loginUrl(`${BASE_PATH}/`));
  }, []);
  return <Spin style={{ display: "block", marginTop: 120 }} />;
}
