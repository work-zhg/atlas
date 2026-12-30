"use client";

import { errorText } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App } from "antd";

export function useAct() {
  const { message } = App.useApp();
  const qc = useQueryClient();
  return async (doing: () => Promise<unknown>, done: string): Promise<boolean> => {
    try {
      await doing();
      message.success(done);
      return true;
    } catch (e) {
      message.error(errorText(e));
      return false;
    } finally {
      void qc.invalidateQueries();
    }
  };
}
