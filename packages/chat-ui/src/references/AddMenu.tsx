import { Icon } from "@atlas/ui";

import styles from "./references.module.css";
import type { ReferenceSource } from "./source";

interface Props {
  sources: ReferenceSource[];
  onSource: (source: ReferenceSource) => void;
  onFile?: () => void;
}

export function AddMenu({ sources, onSource, onFile }: Props) {
  return (
    <div className={styles.menu}>
      {sources.map((s, i) => (
        <button key={s.system} type="button" onClick={() => onSource(s)}>
          <Icon name={s.icon} size={15} />
          <span>引用 {s.name}</span>
          {i === 0 && <kbd>@</kbd>}
        </button>
      ))}
      {onFile && (
        <button type="button" onClick={onFile}>
          <Icon name="clip" size={15} />
          <span>添加文件</span>
        </button>
      )}
    </div>
  );
}
