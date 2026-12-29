"use client";

import { Form, Input } from "antd";

import { t } from "@/i18n";
import type { Visibility } from "@/lib/types";

import { Choice } from "./bits";

export interface ProjectFields {
  name: string;
  description: string;
  visibility: Visibility;
}

const VISIBILITY: { value: Visibility; title: string; note: string }[] = [
  { value: "public", title: t("project.public"), note: t("project.publicNote") },
  { value: "private", title: t("project.private"), note: t("project.privateNote") },
];

export function ProjectFieldItems() {
  return (
    <>
      <Form.Item name="name" label={t("common.name")} rules={[{ required: true, whitespace: true, message: t("project.enterName") }]}>
        <Input maxLength={60} placeholder={t("project.nameExample")} />
      </Form.Item>
      <Form.Item name="description" label={t("common.description")}>
        <Input.TextArea rows={2} maxLength={500} placeholder={t("project.descriptionNote")} />
      </Form.Item>
      <Form.Item name="visibility" label={t("common.visibility")}>
        <Choice label={t("common.visibility")} options={VISIBILITY} />
      </Form.Item>
    </>
  );
}
