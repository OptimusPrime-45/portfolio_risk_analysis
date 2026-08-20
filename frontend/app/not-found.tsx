import Link from "next/link";
import { SearchX } from "lucide-react";
import { buttonVariants } from "@/components/ui/button";

export default function NotFound() {
  return (
    <div className="flex min-h-[60vh] flex-col items-center justify-center gap-3 p-6 text-center">
      <SearchX aria-hidden className="size-7 text-faint-foreground" />
      <h1 className="text-lg font-semibold tracking-tight">Page not found</h1>
      <p className="max-w-sm text-sm text-muted-foreground">
        That screen does not exist. It may have moved, or the link may be pointing at a
        client or run that is no longer available.
      </p>
      <Link href="/" className={buttonVariants({ variant: "secondary", size: "sm" })}>
        Back to start
      </Link>
    </div>
  );
}
