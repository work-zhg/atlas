"use client";

/**
 * 数据平台 · 补数据：把过去一段日期重新搬、重新算。一天一天往前补，不和每天的批次抢；
 * 每一天都是算完、检查通过才换上去。
 */
import { DataTable, PageHead, RowActions, usePaging } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Checkbox, DatePicker, Form, Input, Modal, Select, Tag } from "antd";
import type { Dayjs } from "dayjs";
import { useMemo, useState } from "react";

import { errorText } from "@/components/common";
import { Icon } from "@/components/Icon";
import { dateTime } from "@/lib/format";
import { LAYER, useBackfills, useOverview, usePipeline, useTables, type Backfill } from "@/lib/pipeline";

const STATUS: Record<Backfill["status"], [string, string]> = {
  running: ["在补", "processing"],
  done: ["补完了", "success"],
  cancelled: ["已停掉", "default"],
};

export default function BackfillsPage() {
  const paging = usePaging();
  const q = useBackfills(paging.page);
  const { data: tables } = useTables();
  const { api, writable } = usePipeline();
  const qc = useQueryClient();
  const { modal, message } = App.useApp();
  const [creating, setCreating] = useState(false);
  const titles = useMemo(() => new Map(tables?.data.map((t) => [t.code, t.title])), [tables]);

  const cancel = (b: Backfill) =>
    modal.confirm({
      title: "停掉这次补数据？",
      content: "已经补好的日期保留，还没补的不再继续。",
      okText: "停掉",
      okButtonProps: { danger: true },
      onOk: async () => {
        try {
          await api!.post(`/pipeline/backfills/${b.backfill_uuid}/cancel`);
          await qc.invalidateQueries({ queryKey: ["pipeline"] });
        } catch (e) {
          message.error(errorText(e));
        }
      },
    });

  return (
    <>
      <PageHead
        title="补数据"
        sub="把过去一段日期重新搬、重新算：加工规则改了，或者那几天的数据有问题时用"
        extra={
          <Button type="primary" icon={<Icon name="plus" size={14} />} disabled={!writable} onClick={() => setCreating(true)}>
            补数据
          </Button>
        }
      />
      <DataTable<Backfill>
        rowKey="backfill_uuid"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={q.data?.data}
        pagination={paging.pagination(q.data?.total)}
        empty="没有补过数据"
        columns={[
          { title: "日期", width: 220, render: (_, b) => <span className="ops-nw">{b.date_from === b.date_to ? b.date_from : `${b.date_from} 至 ${b.date_to}`}</span> },
          {
            title: "补哪些表",
            render: (_, b) => (
              <>
                {b.tasks.map((t) => titles.get(t) ?? t).join("、")}
                {b.with_downstream && <div className="ops-sub">用到它们的表一起重算</div>}
              </>
            ),
          },
          { title: "原因", width: 240, dataIndex: "reason" },
          {
            title: "状态",
            width: 170,
            render: (_, b) => (
              <>
                <Tag color={STATUS[b.status][1]}>{STATUS[b.status][0]}</Tag>
                {b.status === "running" && b.next_date && <div className="ops-sub">下一天 {b.next_date}</div>}
              </>
            ),
          },
          {
            title: "发起",
            width: 180,
            render: (_, b) => (
              <>
                <div>{b.operator}</div>
                <div className="ops-sub ops-nw">{dateTime(b.created_at)}</div>
              </>
            ),
          },
          {
            width: 80,
            render: (_, b) => <RowActions items={[writable && b.status === "running" && { key: "cancel", label: "停掉", danger: true, onClick: () => cancel(b) }]} />,
          },
        ]}
      />
      {creating && <Create onClose={() => setCreating(false)} />}
    </>
  );
}

interface Values {
  tasks: string[];
  range: [Dayjs, Dayjs];
  with_downstream: boolean;
  reason: string;
}

function Create({ onClose }: { onClose: () => void }) {
  const { data: tables } = useTables();
  const { data: overview } = useOverview();
  const { api } = usePipeline();
  const qc = useQueryClient();
  const { message } = App.useApp();
  const [form] = Form.useForm<Values>();
  const [saving, setSaving] = useState(false);

  const submit = async (v: Values) => {
    setSaving(true);
    try {
      await api!.post("/pipeline/backfills", {
        tasks: v.tasks,
        date_from: v.range[0].format("YYYY-MM-DD"),
        date_to: v.range[1].format("YYYY-MM-DD"),
        with_downstream: v.with_downstream,
        reason: v.reason,
      });
      message.success("开始补了，一天一天往前");
      await qc.invalidateQueries({ queryKey: ["pipeline"] });
      onClose();
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal open title="补数据" okText="开始补" confirmLoading={saving} onOk={() => form.submit()} onCancel={onClose} width={560}>
      <Form form={form} layout="vertical" onFinish={(v) => void submit(v)} initialValues={{ with_downstream: true }}>
        <Form.Item name="tasks" label="从哪些表开始补" rules={[{ required: true, message: "至少选一张表" }]}>
          <Select
            mode="multiple"
            optionFilterProp="label"
            options={(tables?.data ?? []).map((t) => ({ value: t.code, label: `${t.title}（${LAYER[t.layer]}）` }))}
          />
        </Form.Item>
        <Form.Item name="with_downstream" valuePropName="checked">
          <Checkbox>用到它们的表也一起重算</Checkbox>
        </Form.Item>
        <Form.Item name="range" label="日期" rules={[{ required: true, message: "要选日期" }]}>
          <DatePicker.RangePicker
            style={{ width: "100%" }}
            // 还没过完的日子补不了
            disabledDate={(d) => !!overview && d.format("YYYY-MM-DD") > overview.due}
          />
        </Form.Item>
        <Form.Item name="reason" label="原因" rules={[{ required: true, whitespace: true, message: "写一下为什么要补" }]}>
          <Input maxLength={500} placeholder="如：费用口径改了，重算上个月" />
        </Form.Item>
      </Form>
    </Modal>
  );
}
