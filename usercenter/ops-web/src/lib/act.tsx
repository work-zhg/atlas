import { errorText } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App } from "antd";

export function useAct() {
  const { message } = App.useApp();
  const qc = useQueryClient();
  return async (fn: () => Promise<unknown>, done: string, keys: unknown[][] = []) => {
    try {
      await fn();
      await Promise.all(keys.map((k) => qc.invalidateQueries({ queryKey: k })));
      if (done) message.success(done);
      return true;
    } catch (e) {
      message.error(errorText(e));
      return false;
    }
  };
}
