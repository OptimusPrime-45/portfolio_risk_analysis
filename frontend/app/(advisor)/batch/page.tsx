import type { Metadata } from "next";
import { BatchView } from "./batch-view";

export const metadata: Metadata = {
  title: "Book opportunities",
  description: "Advisor- or firm-wide analysis rollup.",
};

/** README section 12.8 / section 6.3 — the book-wide rollup. */
export default function BatchPage() {
  return <BatchView />;
}
