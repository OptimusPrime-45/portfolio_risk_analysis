import { ClientHoldingsView } from "./client-holdings-view";

/** Normalised holdings for the client's latest snapshot. */
export default async function ClientHoldingsPage(
  props: PageProps<"/clients/[investorId]/holdings">,
) {
  const { investorId } = await props.params;
  return <ClientHoldingsView investorId={investorId} />;
}
