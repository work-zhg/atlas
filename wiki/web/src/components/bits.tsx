import styles from "./bits.module.css";

export function Choice<V extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value?: V;
  options: { value: V; title: string; note: string }[];
  onChange?: (value: V) => void;
}) {
  return (
    <div className={styles.choices} role="radiogroup" aria-label={label}>
      {options.map((o) => (
        <button key={o.value} type="button" role="radio" aria-checked={o.value === value} className={styles.choice} onClick={() => onChange?.(o.value)}>
          <span className={styles.dot} />
          <span>
            <b>{o.title}</b>
            <span className={styles.note}>{o.note}</span>
          </span>
        </button>
      ))}
    </div>
  );
}
