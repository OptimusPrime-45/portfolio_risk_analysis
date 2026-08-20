import type { LucideIcon } from "lucide-react";
import {
  Activity,
  ClipboardList,
  FileText,
  Gauge,
  History,
  LayoutDashboard,
  Layers,
  ListChecks,
  PieChart,
  ScrollText,
  SlidersHorizontal,
  Upload,
  Users,
} from "lucide-react";
import { ROLE, type Role } from "@/types/enums";

/**
 * Sidebar definitions per role. The screens themselves are built by another
 * agent — this file only declares where the shell links to.
 */

export interface NavItemDef {
  href: string;
  label: string;
  icon: LucideIcon;
  description?: string;
  /** Match nested routes too (`/clients/123` highlights "Clients"). */
  matchNested?: boolean;
  /** Shown as a small trailing pill, e.g. "read-only" for admins. */
  tag?: string;
}

export interface NavSectionDef {
  label?: string;
  items: NavItemDef[];
}

export const ADVISOR_NAV: NavSectionDef[] = [
  {
    items: [
      {
        href: "/dashboard",
        label: "Action queue",
        icon: ListChecks,
        description: "Who to call first, and why",
      },
      {
        href: "/clients",
        label: "Clients",
        icon: Users,
        description: "Book of clients and health",
        matchNested: true,
      },
    ],
  },
  {
    label: "Analysis",
    items: [
      {
        href: "/batch",
        label: "Book opportunities",
        icon: Layers,
        description: "Advisor-wide rollup",
      },
      {
        href: "/upload",
        label: "Upload CAS",
        icon: Upload,
        description: "Ingest holdings and validate",
      },
      {
        href: "/reports",
        label: "Reports",
        icon: FileText,
        description: "Client PDF packs",
      },
    ],
  },
];

export const ADMIN_NAV: NavSectionDef[] = [
  {
    items: [
      {
        href: "/overview",
        label: "Firm overview",
        icon: LayoutDashboard,
        description: "Insight distribution and ₹ at risk",
      },
    ],
  },
  {
    label: "Configuration",
    items: [
      {
        href: "/rules",
        label: "Rule catalogue",
        icon: SlidersHorizontal,
        description: "Definitions, scopes and thresholds",
        matchNested: true,
      },
      {
        href: "/models",
        label: "Model portfolios",
        icon: PieChart,
        description: "Allocation bands per risk profile",
      },
      {
        href: "/scoring",
        label: "Scoring & severity",
        icon: Gauge,
        description: "Weights, bands, health deductions",
      },
    ],
  },
  {
    label: "Governance",
    items: [
      { href: "/users", label: "Users & assignment", icon: Users, matchNested: true },
      { href: "/audit", label: "Audit log", icon: ScrollText },
    ],
  },
  {
    label: "Advisor surfaces",
    items: [
      { href: "/dashboard", label: "Action queue", icon: ListChecks, tag: "read-only" },
      {
        href: "/clients",
        label: "Clients",
        icon: ClipboardList,
        matchNested: true,
        tag: "all",
      },
    ],
  },
];

export function navForRole(role: Role): NavSectionDef[] {
  return role === ROLE.ADMIN ? ADMIN_NAV : ADVISOR_NAV;
}

/** Icons reused by the screens for consistency. */
export const NAV_ICONS = { Activity, History, LayoutDashboard } as const;

export function isNavItemActive(pathname: string, item: NavItemDef): boolean {
  if (pathname === item.href) return true;
  return Boolean(item.matchNested) && pathname.startsWith(`${item.href}/`);
}
