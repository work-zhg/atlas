"use client";

import { Icon } from "@atlas/ui";
import { t } from "../i18n";
import type { Todo } from "../lib/events";
import styles from "./chat.module.css";

export function TodoCard({ todos, title = t("todo.plan") }: { todos: Todo[]; title?: string }) {
  if (todos.length === 0) return null;

  const done = todos.filter((t) => t.status === "completed").length;

  return (
    <div className={styles.todoCard}>
      <div className={styles.todoCardHead}>
        <Icon name="todo" size={14} />
        {title}
        <span style={{ marginLeft: "auto", fontWeight: 400, color: "var(--fg-3)" }}>
          {done}/{todos.length}
        </span>
      </div>
      <ul style={{ listStyle: "none", margin: 0, padding: 0 }}>
        {todos.map((todo, i) => (
          <li
            key={todo.id ?? i}
            className={[
              styles.todo,
              todo.status === "completed" ? styles.todoDone : "",
              todo.status === "in_progress" ? styles.todoDoing : "",
            ]
              .filter(Boolean)
              .join(" ")}
          >
            <span className={styles.todoMark} aria-hidden="true" />
            <span className={styles.todoText}>{todo.content}</span>
            <span className="sr-only">
              {todo.status === "completed" ? t("common.completed") : todo.status === "in_progress" ? t("common.inProgress") : t("todo.items")}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
