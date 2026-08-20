"use client";

import * as React from "react";
import Link from "next/link";
import { buttonVariants } from "@/components/ui/button";
import { ErrorState } from "@/components/common/states";

/** Route-level error boundary for anything the segment boundaries miss. */
export default function AppError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  React.useEffect(() => {
    console.error(error);
  }, [error]);

  return (
    <div className="flex min-h-[60vh] items-center justify-center p-6">
      <div className="w-full max-w-md">
        <ErrorState
          error={error}
          onRetry={reset}
          description="The screen failed to render. Retrying is usually enough; if it keeps happening the analysis service may be unavailable."
        />
        {error.digest ? (
          <p className="mt-3 text-center text-2xs text-faint-foreground">
            Reference: {error.digest}
          </p>
        ) : null}
        <div className="mt-3 flex justify-center">
          <Link href="/" className={buttonVariants({ variant: "ghost", size: "sm" })}>
            Back to start
          </Link>
        </div>
      </div>
    </div>
  );
}
