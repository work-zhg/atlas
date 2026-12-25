"use client";

import { PageHead } from "@atlas/ui";
import { DataList, DataTypeGrants } from "@/components/data";

export default function AllDataPage() {
  return (
    <>
      <PageHead title="数据" sub="谁能访问哪些数据：可以授权某类数据的全部，也可以看每条数据的授权；两种授权取高。" />
      <DataTypeGrants />
      <DataList />
    </>
  );
}
