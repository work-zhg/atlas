"use client";

import { PageHead } from "@/components/common";
import { DataList, DataTypeGrants } from "@/components/data";

/** 权限 › 数据：谁能访问哪些数据。整类授权（某类数据的全部）和单条数据的授权放在一页，两者取高。 */
export default function AllDataPage() {
  return (
    <>
      <PageHead title="数据" sub="谁能访问哪些数据：可以授权某类数据的全部，也可以看每条数据的授权；两种授权取高。" />
      <DataTypeGrants />
      <DataList />
    </>
  );
}
