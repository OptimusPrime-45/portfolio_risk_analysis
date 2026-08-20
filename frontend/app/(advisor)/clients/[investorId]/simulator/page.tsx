import { SimulatorView } from "./simulator-view";

/** README section 12.6 — the what-if simulator. */
export default async function ClientSimulatorPage(
  props: PageProps<"/clients/[investorId]/simulator">,
) {
  const { investorId } = await props.params;
  return <SimulatorView investorId={investorId} />;
}
