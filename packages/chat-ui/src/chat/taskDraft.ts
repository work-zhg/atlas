"use client";

import { createContext, type ReactNode } from "react";

import type { TaskDraft } from "../lib/events";

export type RenderTaskDraft = (draft: TaskDraft) => ReactNode;

export const TaskDraftCard = createContext<RenderTaskDraft | undefined>(undefined);
