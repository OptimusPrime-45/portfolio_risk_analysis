"use client";

import { create } from "zustand";
import { persist } from "zustand/middleware";

export type ThemePreference = "light" | "dark" | "system";

interface UiState {
  sidebarCollapsed: boolean;
  toggleSidebar: () => void;
  setSidebarCollapsed: (collapsed: boolean) => void;

  /** Mobile drawer for the sidebar. Not persisted. */
  mobileNavOpen: boolean;
  setMobileNavOpen: (open: boolean) => void;

  theme: ThemePreference;
  setTheme: (theme: ThemePreference) => void;

  /** Compact table density for advisors who want more rows on screen. */
  density: "comfortable" | "compact";
  setDensity: (density: "comfortable" | "compact") => void;
}

export const useUiStore = create<UiState>()(
  persist(
    (set) => ({
      sidebarCollapsed: false,
      toggleSidebar: () => set((s) => ({ sidebarCollapsed: !s.sidebarCollapsed })),
      setSidebarCollapsed: (sidebarCollapsed) => set({ sidebarCollapsed }),

      mobileNavOpen: false,
      setMobileNavOpen: (mobileNavOpen) => set({ mobileNavOpen }),

      theme: "system",
      setTheme: (theme) => set({ theme }),

      density: "comfortable",
      setDensity: (density) => set({ density }),
    }),
    {
      name: "pri-ui",
      partialize: (state) => ({
        sidebarCollapsed: state.sidebarCollapsed,
        theme: state.theme,
        density: state.density,
      }),
    },
  ),
);
