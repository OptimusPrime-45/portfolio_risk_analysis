import { ClientInsightsView } from "./client-insights-view";

/**
 * README section 12.4 — the prioritised insight cards, each carrying its full
 * section 7.4 evidence payload behind the "Why this fired" expander.
 */
export default async function ClientInsightsPage(
  props: PageProps<"/clients/[investorId]/insights">,
) {
  const { investorId } = await props.params;
  const { insight } = await props.searchParams;
  const focusId = Array.isArray(insight) ? insight[0] : insight;
  return <ClientInsightsView investorId={investorId} focusInsightId={focusId} />;
}
