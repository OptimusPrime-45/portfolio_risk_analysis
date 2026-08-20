import type { Metadata } from "next";
import { ClientListView } from "./client-list-view";

export const metadata: Metadata = {
  title: "Clients",
  description: "Book of clients with health score, open insights and AUM.",
};

/** README section 12.2 — the book, with the chips that decide who to open. */
export default function ClientsPage() {
  return <ClientListView />;
}
