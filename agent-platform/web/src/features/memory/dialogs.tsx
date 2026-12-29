"use client";

import { errorText } from "@atlas/ui";
import { App, Form, Input, Modal, Radio, Select, Switch } from "antd";
import { useEffect, useState } from "react";

import { t } from "@/i18n";
import { memoryApi, useMemoryMutation } from "@/api/memories";
import type { MemoryEntry, MemoryTopic } from "@/api/types";

const NEW_TOPIC = "__new__";

function topicOptions(topics: MemoryTopic[]) {
  return topics.map((topic) => ({ value: topic.code, label: topic.resident ? t("memory.residentTopic", { code: topic.code }) : topic.code }));
}

export function AddEntryModal({
  open,
  topics,
  defaultTopic,
  onClose,
}: {
  open: boolean;
  topics: MemoryTopic[];
  defaultTopic: string | null;
  onClose: () => void;
}) {
  const { message } = App.useApp();
  const [form] = Form.useForm();
  const add = useMemoryMutation(memoryApi.addEntry);
  const target = Form.useWatch("topic", form);

  useEffect(() => {
    if (open) {
      form.resetFields();
      form.setFieldsValue({ topic: defaultTopic ?? topics[0]?.code ?? NEW_TOPIC, resident: false });
    }
  }, [open, defaultTopic, topics, form]);

  async function submit() {
    const v = await form.validateFields();
    const creating = v.topic === NEW_TOPIC;
    try {
      const r = await add.mutateAsync({
        topic: creating ? v.newTopic.trim() : v.topic,
        content: v.content.trim(),
        topic_description: creating ? v.description.trim() : undefined,
        resident: creating ? v.resident : undefined,
      });
      message.success(t("memory.remembered", { number: r.number }));
      onClose();
    } catch (e) {
      message.error(errorText(e));
    }
  }

  return (
    <Modal title={t("memory.add")} open={open} onCancel={onClose} onOk={submit} okText={t("common.save")} confirmLoading={add.isPending}>
      <Form form={form} layout="vertical" requiredMark={false}>
        <Form.Item
          name="content"
          label={t("common.content")}
          extra={t("memory.contentHint")}
          rules={[{ required: true, whitespace: true, message: t("memory.contentRequired") }]}
        >
          <Input.TextArea autoSize={{ minRows: 2, maxRows: 6 }} maxLength={4000} />
        </Form.Item>
        <Form.Item name="topic" label={t("memory.topic")}>
          <Select options={[...topicOptions(topics), { value: NEW_TOPIC, label: t("memory.newTopic") }]} />
        </Form.Item>
        {target === NEW_TOPIC && (
          <>
            <Form.Item
              name="newTopic"
              label={t("memory.topicCode")}
              extra={t("memory.topicCodeHint")}
              rules={[{ required: true, whitespace: true, message: t("memory.topicCodeRequired") }]}
            >
              <Input maxLength={64} />
            </Form.Item>
            <Form.Item
              name="description"
              label={t("memory.topicScope")}
              extra={t("memory.topicScopeHint")}
              rules={[{ required: true, whitespace: true, message: t("memory.topicScopeRequired") }]}
            >
              <Input maxLength={300} />
            </Form.Item>
            <Form.Item name="resident" label={t("memory.resident")} valuePropName="checked" extra={t("memory.residentHint")}>
              <Switch />
            </Form.Item>
          </>
        )}
      </Form>
    </Modal>
  );
}

export function CorrectEntryModal({
  entry,
  topics,
  onClose,
}: {
  entry: MemoryEntry | null;
  topics: MemoryTopic[];
  onClose: () => void;
}) {
  const { message } = App.useApp();
  const [form] = Form.useForm();
  const correct = useMemoryMutation((v: { number: number; content: string; topic?: string }) =>
    memoryApi.correctEntry(v.number, { content: v.content, topic: v.topic }),
  );

  useEffect(() => {
    if (entry) form.setFieldsValue({ content: entry.content, topic: entry.topic });
  }, [entry, form]);

  async function submit() {
    if (!entry) return;
    const v = await form.validateFields();
    try {
      const r = await correct.mutateAsync({
        number: entry.number,
        content: v.content.trim(),
        topic: v.topic !== entry.topic ? v.topic : undefined,
      });
      message.success(t("memory.corrected", { old: entry.number, new: r.number }));
      onClose();
    } catch (e) {
      message.error(errorText(e));
    }
  }

  return (
    <Modal
      title={t("memory.correctTitle", { number: entry?.number ?? "" })}
      open={entry !== null}
      onCancel={onClose}
      onOk={submit}
      okText={t("common.save")}
      confirmLoading={correct.isPending}
    >
      <p style={{ color: "var(--fg-2)", fontSize: 13, marginTop: 0 }}>
        {t("memory.correctHint")}
      </p>
      <Form form={form} layout="vertical" requiredMark={false}>
        <Form.Item name="content" label={t("common.content")} rules={[{ required: true, whitespace: true }]}>
          <Input.TextArea autoSize={{ minRows: 2, maxRows: 6 }} maxLength={4000} />
        </Form.Item>
        <Form.Item name="topic" label={t("memory.topic")}>
          <Select options={topicOptions(topics)} />
        </Form.Item>
      </Form>
    </Modal>
  );
}

export function MoveEntriesModal({
  numbers,
  topics,
  onClose,
}: {
  numbers: number[] | null;
  topics: MemoryTopic[];
  onClose: () => void;
}) {
  const { message } = App.useApp();
  const [target, setTarget] = useState<string>();
  const move = useMemoryMutation((v: { numbers: number[]; to: string }) => memoryApi.moveEntries(v.numbers, v.to));

  useEffect(() => setTarget(undefined), [numbers]);

  async function submit() {
    if (!numbers || !target) return;
    try {
      await move.mutateAsync({ numbers, to: target });
      message.success(t("memory.moved", { target }));
      onClose();
    } catch (e) {
      message.error(errorText(e));
    }
  }

  return (
    <Modal
      title={t("memory.moveCount", { count: numbers?.length ?? 0 })}
      open={numbers !== null}
      onCancel={onClose}
      onOk={submit}
      okText={t("memoryOp.move")}
      okButtonProps={{ disabled: !target }}
      confirmLoading={move.isPending}
    >
      <p style={{ color: "var(--fg-2)", fontSize: 13, marginTop: 0 }}>{t("memory.moveHint")}</p>
      <Select style={{ width: "100%" }} placeholder={t("memory.chooseTopic")} value={target} onChange={setTarget} options={topicOptions(topics)} />
    </Modal>
  );
}

export function TopicEditModal({ topic, onClose }: { topic: MemoryTopic | null; onClose: () => void }) {
  const { message } = App.useApp();
  const [form] = Form.useForm();
  const update = useMemoryMutation((v: { code: string; description: string; resident: boolean }) =>
    memoryApi.updateTopic(v.code, { description: v.description, resident: v.resident }),
  );

  useEffect(() => {
    if (topic) form.setFieldsValue({ description: topic.description, resident: topic.resident ? "yes" : "no" });
  }, [topic, form]);

  async function submit() {
    if (!topic) return;
    const v = await form.validateFields();
    try {
      await update.mutateAsync({ code: topic.code, description: v.description.trim(), resident: v.resident === "yes" });
      message.success(t("memory.savedNextTurn"));
      onClose();
    } catch (e) {
      message.error(errorText(e));
    }
  }

  return (
    <Modal
      title={t("memory.topicNamed", { code: topic?.code ?? "" })}
      open={topic !== null}
      onCancel={onClose}
      onOk={submit}
      okText={t("common.save")}
      confirmLoading={update.isPending}
    >
      <Form form={form} layout="vertical" requiredMark={false}>
        <Form.Item
          name="description"
          label={t("memory.topicScope")}
          extra={t("memory.topicScopeHint")}
          rules={[{ required: true, whitespace: true }]}
        >
          <Input.TextArea autoSize={{ minRows: 2, maxRows: 4 }} maxLength={300} />
        </Form.Item>
        <Form.Item name="resident" label={t("memory.loading")}>
          <Radio.Group
            options={[
              { value: "yes", label: t("memory.residentOption") },
              { value: "no", label: t("memory.onDemandOption") },
            ]}
          />
        </Form.Item>
      </Form>
    </Modal>
  );
}
