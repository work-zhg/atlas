"use client";

import { Form, Input } from "antd";

import type { Visibility } from "@/lib/types";

import { Choice } from "./bits";

export interface ProjectFields {
  name: string;
  description: string;
  visibility: Visibility;
}

const VISIBILITY: { value: Visibility; title: string; note: string }[] = [
  { value: "public", title: "公开", note: "企业全部成员可查看" },
  { value: "private", title: "私有", note: "仅项目成员可查看" },
];

export function ProjectFieldItems() {
  return (
    <>
      <Form.Item name="name" label="名称" rules={[{ required: true, whitespace: true, message: "请填写名称" }]}>
        <Input maxLength={60} placeholder="例如：采购制度" />
      </Form.Item>
      <Form.Item name="description" label="描述">
        <Input.TextArea rows={2} maxLength={500} placeholder="AI 根据描述判断内容所属的项目" />
      </Form.Item>
      <Form.Item name="visibility" label="可见范围">
        <Choice label="可见范围" options={VISIBILITY} />
      </Form.Item>
    </>
  );
}
