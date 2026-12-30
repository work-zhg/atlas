"use client";

import { Spin } from "antd";
import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { useMe } from "@/lib/hooks";

export default function Home() {
  const router = useRouter();
  const { data: me } = useMe();
  useEffect(() => {
    if (me) router.replace(me.categories.length ? "/alerts" : "/channels");
  }, [me, router]);
  return <Spin style={{ display: "block", marginTop: 120 }} />;
}
