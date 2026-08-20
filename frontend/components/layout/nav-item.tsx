"use client";

import * as React from "react";
import Link from "next/link";
import { cn } from "@/lib/utils";
import { Tooltip } from "@/components/ui/tooltip";
import type { NavItemDef } from "@/config/nav";

export interface NavItemProps {
  item: NavItemDef;
  active: boolean;
  collapsed?: boolean;
  onNavigate?: () => void;
}

export function NavItem({ item, active, collapsed, onNavigate }: NavItemProps) {
  const Icon = item.icon;

  const link = (
    <Link
      href={item.href}
      onClick={onNavigate}
      aria-current={active ? "page" : undefined}
      title={collapsed ? item.label : undefined}
      className={cn(
        "group relative flex items-center gap-2.5 rounded-md px-2.5 py-2 text-sm transition-colors outline-none focus-visible:ring-2 focus-visible:ring-ring/50",
        collapsed && "justify-center px-0",
        active
          ? "bg-primary-soft font-medium text-primary"
          : "text-muted-foreground hover:bg-surface-2 hover:text-foreground",
      )}
    >
      {active ? (
        <span
          aria-hidden
          className="absolute inset-y-1.5 left-0 w-0.5 rounded-full bg-primary"
        />
      ) : null}
      <Icon aria-hidden className="size-4 shrink-0" />
      {collapsed ? null : (
        <>
          <span className="truncate">{item.label}</span>
          {item.tag ? (
            <span className="ml-auto rounded-full border border-border px-1.5 py-px text-2xs text-faint-foreground">
              {item.tag}
            </span>
          ) : null}
        </>
      )}
    </Link>
  );

  if (!collapsed) return link;
  return (
    <Tooltip side="right" content={item.label} className="w-full">
      {link}
    </Tooltip>
  );
}
