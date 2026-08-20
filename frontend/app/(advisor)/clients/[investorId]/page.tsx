import { PortfolioSummaryView } from "./portfolio-summary-view";

/**
 * README section 12.3 — totals, allocation, sector exposure, top holdings and
 * the health gauge with the deductions that produced it.
 */
export default async function ClientSummaryPage(
  props: PageProps<"/clients/[investorId]">,
) {
  const { investorId } = await props.params;
  return <PortfolioSummaryView investorId={investorId} />;
}
