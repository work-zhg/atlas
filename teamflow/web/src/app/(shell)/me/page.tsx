"use client";

import { useEffect } from "react";

import { Loading } from "@/components/ui";
import { ucProfileUrl } from "@atlas/shell-ui";

export default function MePage() {
  useEffect(() => window.location.replace(ucProfileUrl()), []);
  return <Loading />;
}
