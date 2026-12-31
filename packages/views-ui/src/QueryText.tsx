import styles from "./query.module.css";
import { type QueryLanguage, type TokenKind, tokens } from "./tokens";

const LOOK: Record<TokenKind, string | undefined> = {
  plain: undefined,
  comment: styles.comment,
  string: styles.string,
  keyword: styles.keyword,
  call: styles.call,
  number: styles.number,
};

export function Painted({ language, text }: { language: QueryLanguage; text: string }) {
  return tokens(language, text).map(({ kind, text: part }, i) =>
    kind === "plain" ? part : (
      <span key={i} className={LOOK[kind]}>
        {part}
      </span>
    ),
  );
}

export function QueryText({ language, text, bare }: { language: QueryLanguage; text: string; bare?: boolean }) {
  return (
    <pre className={bare ? styles.text : `${styles.text} ${styles.boxed}`}>
      <Painted language={language} text={text} />
    </pre>
  );
}
