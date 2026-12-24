"use client";

import { ErrorBox } from "@atlas/ui";
import { Tooltip } from "antd";
import dayjs from "dayjs";

import { LEVEL, type Level, type VolumeSlot } from "@/lib/logs";

import styles from "./logs.module.css";

const ORDER: Level[] = ["error", "warning", "info"];

/** 每一段时间有多少行，按级别分色。点一根只看那一段 */
export function Volume({ data, error, onPick }: { data: VolumeSlot[] | undefined; error: unknown; onPick: (from: string, to: string) => void }) {
  if (error) return <ErrorBox error={error} />;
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
                    {LEVEL[l].label} {s[l]}
                  </div>
                ))}
              </>
            }
          >
            <button type="button" aria-label={`只看 ${at(s.at)} 起的这一段，共 ${total(s)} 行`} onClick={() => onPick(s.at, dayjs(s.at).add(step).toISOString())}>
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
