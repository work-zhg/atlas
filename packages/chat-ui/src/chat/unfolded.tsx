"use client";

import { createContext, useContext, useState, type ReactNode } from "react";

const Choices = createContext(new Map<string, boolean>());

export function KeepUnfolded({ children }: { children: ReactNode }) {
  const [choices] = useState(() => new Map<string, boolean>());
  return <Choices.Provider value={choices}>{children}</Choices.Provider>;
}

export function useUnfolded(id: string, byDefault = false): [boolean, () => void] {
  const choices = useContext(Choices);
  const [chosen, setChosen] = useState(() => choices.get(id));
  const open = chosen ?? byDefault;
  const toggle = () => {
    choices.set(id, !open);
    setChosen(!open);
  };
  return [open, toggle];
}
