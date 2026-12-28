import type { Mode } from "@pineflow/api-client";
import { create } from "zustand";
import { persist } from "zustand/middleware";

export type Range = "7" | "30" | "90" | "all" | "custom";

interface UiState {
  sidebarCollapsed: boolean;
  codePanelOpen: boolean;
  codePanelWidth: number;
  mode: Mode;
  strategyId: string;
  range: Range;
  from: string;
  to: string;
  set: (values: Partial<Omit<UiState, "set">>) => void;
}

export const useUi = create<UiState>()(
  persist(
    (set) => ({
      sidebarCollapsed: false,
      codePanelOpen: true,
      codePanelWidth: 520,
      mode: "PAPER",
      strategyId: "",
      range: "30",
      from: "",
      to: "",
      set,
    }),
    {
      name: "pineflow.ui",
      partialize: ({ sidebarCollapsed, codePanelOpen, codePanelWidth }) => ({ sidebarCollapsed, codePanelOpen, codePanelWidth }),
    },
  ),
);

export function rangeBounds(range: Range, from: string, to: string, now = new Date()): { since?: string; until?: string } {
  if (range === "all") return {};
  if (range === "custom") {
    const end = to ? new Date(`${to}T00:00:00`) : null;
    end?.setDate(end.getDate() + 1); // Include the whole last day.
    return { since: from ? new Date(`${from}T00:00:00`).toISOString() : undefined, until: end?.toISOString() };
  }
  // Start of a day, so the value (and the query key built from it) is stable between renders.
  const start = new Date(now);
  start.setHours(0, 0, 0, 0);
  start.setDate(start.getDate() - Number(range));
  return { since: start.toISOString() };
}
