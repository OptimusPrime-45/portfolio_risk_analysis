import type { Metadata } from "next";
import { ActionQueueView } from "./action-queue-view";

export const metadata: Metadata = {
  title: "Action queue",
  description: "Cross-client insights ordered by severity, priority and rupees affected.",
};

/**
 * The advisor home screen (README section 12.1 / section 6.1 STEP 9).
 *
 * The page itself is a server component — it holds no state and fetches
 * nothing. The queue below it is interactive (filters, action loop), so that
 * part, and only that part, runs on the client.
 */
export default function DashboardPage() {
  return <ActionQueueView />;
}
