"use client";

import { ErrorBox } from "@atlas/ui";
import { Tooltip } from "antd";
import dayjs from "dayjs";

import { t } from "@/i18n";
import { LEVEL, type Level, type VolumeSlot } from "@/lib/logs";

import styles from "./logs.module.css";

const ORDER: Level[] = ["error", "warning", "info"];

export function Volume({ data, error, onRetry, onPick }: { data: VolumeSlot[] | undefined; error: unknown; onRetry: () => void; onPick: (from: string, to: string) => void }) {
  if (error) return <ErrorBox error={error} onRetry={onRetry} />;
  if (!data?.length) return null;
  const total = (s: VolumeSlot) => s.error + s.warning + s.info;
  const top = Math.max(...data.map(total), 1);
  const step = data.length > 1 ? dayjs(data[1]!.at).diff(data[0]!.at) : 60_000;
  const day = dayjs(data[data.length - 1]!.at).diff(data[0]!.at, "hour") >= 24;
  const at = (iso: string) => dayjs(iso).format(day ? "MM-DD HH:mm" : "HH:mm:ss");
  return (
    <div className={styles.volume}>
      <div className={styles.bars}>
        {data.map((s) => (
          <Tooltip
            key={s.at}
            title={
              <>
                {at(s.at)}
                {ORDER.map((l) => (
                  <div key={l}>
                    {t("volume.levelCount", { level: LEVEL[l].label, count: s[l] })}
                  </div>
                ))}
              </>
            }
          >
            <button type="button" aria-label={t("volume.at", { time: at(s.at), count: total(s) })} onClick={() => onPick(s.at, dayjs(s.at).add(step).toISOString())}>
              {ORDER.map((l) => (
                <i key={l} style={{ height: `${(s[l] / top) * 100}%`, background: LEVEL[l].color }} />
              ))}
            </button>
          </Tooltip>
        ))}
      </div>
      <div className={styles.axis}>
        <span>{at(data[0]!.at)}</span>
        <span>{at(data[data.length - 1]!.at)}</span>
      </div>
    </div>
  );
}
