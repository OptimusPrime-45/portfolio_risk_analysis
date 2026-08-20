import { FundOverlapView } from "./fund-overlap-view";

/** README section 12.7 — the pairwise fund overlap matrix. */
export default async function ClientOverlapPage(
  props: PageProps<"/clients/[investorId]/overlap">,
) {
  const { investorId } = await props.params;
  return <FundOverlapView investorId={investorId} />;
}
