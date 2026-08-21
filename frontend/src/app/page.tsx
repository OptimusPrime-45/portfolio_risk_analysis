"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { LoadingState } from "@/components/ui";
import { useAuth } from "@/lib/auth-context";

/**
 * Landing route. Sends the advisor straight to the queue - the whole product is
 * "open the app, see who to call first", so there is no dashboard in between.
 */
export default function HomePage() {
  const { user, loading } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (loading) return;
    if (!user) {
      router.replace("/login");
    } else if (user.role === "investor") {
      router.replace("/investor");
    } else if (user.role === "admin") {
      router.replace("/admin/assumptions");
    } else {
      router.replace("/queue");
    }
  }, [user, loading, router]);

  return <LoadingState />;
}
