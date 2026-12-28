"use client";

import { Button, Drawer, Space } from "antd";
import type { ReactNode } from "react";

export interface FormDrawerProps {
  title: ReactNode;
  children: ReactNode;
  onClose: () => void;
  onSubmit: () => void;
  okText?: string;
  busy?: boolean;
  disabled?: boolean;
  hint?: string;
  extra?: ReactNode;
  notice?: ReactNode;
  width?: number;
}

export function FormDrawer({ title, children, onClose, onSubmit, okText = "保存", busy, disabled, hint, extra, notice, width = 560 }: FormDrawerProps) {
  return (
    <Drawer
      open
      title={title}
      width={width}
      maskClosable={false}
      onClose={onClose}
      footer={
        <>
          {notice && <div style={{ margin: "4px 0 12px" }}>{notice}</div>}
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
            <span>{extra}</span>
            <Space>
              <Button onClick={onClose}>取消</Button>
              <Button type="primary" loading={busy} disabled={disabled} title={hint} onClick={onSubmit}>
                {okText}
              </Button>
            </Space>
          </div>
        </>
      }
    >
      {children}
    </Drawer>
  );
}
