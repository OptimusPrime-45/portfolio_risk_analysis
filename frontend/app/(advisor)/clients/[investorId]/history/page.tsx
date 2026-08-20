import { RunHistoryView } from "./run-history-view";

/**
 * Demo Scenario 5 — pick two runs and see what the threshold change did:
 * insight count delta, severity mix, health score movement and both config
 * fingerprints.
 */
export default async function ClientHistoryPage(
  props: PageProps<"/clients/[investorId]/history">,
) {
  const { investorId } = await props.params;
  return <RunHistoryView investorId={investorId} />;
}
