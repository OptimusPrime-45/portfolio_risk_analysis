import * as React from "react";
import { ShieldCheck, UserRound } from "lucide-react";
import { cn } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { ROLE, type Role } from "@/types/enums";

const ROLE_LABEL: Record<Role, string> = {
  [ROLE.ADVISOR]: "Advisor",
  [ROLE.ADMIN]: "Admin",
};

export interface RoleBadgeProps {
  role: Role;
  className?: string;
  size?: "sm" | "md";
  showIcon?: boolean;
}

/** Who you are signed in as — shown in the topbar and the user menu. */
export function RoleBadge({ role, className, size = "sm", showIcon = true }: RoleBadgeProps) {
  const isAdmin = role === ROLE.ADMIN;
  const Icon = isAdmin ? ShieldCheck : UserRound;
  return (
    <Badge
      size={size}
      variant={isAdmin ? "primary" : "neutral"}
      className={cn("gap-1", className)}
    >
      {showIcon ? <Icon aria-hidden className="size-3" /> : null}
      {ROLE_LABEL[role]}
    </Badge>
  );
}

export { ROLE_LABEL };
