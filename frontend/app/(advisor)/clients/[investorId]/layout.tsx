import { ClientShell } from "./client-shell";

/**
 * The per-client shell: identity header, run selector and tab strip.
 *
 * `params` is a promise in Next 16 — the whole point of awaiting it here is so
 * the tabs below can stay a client component without every page re-deriving
 * the investor id from the pathname.
 */
export default async function ClientLayout(props: LayoutProps<"/clients/[investorId]">) {
  const { investorId } = await props.params;
  return <ClientShell investorId={investorId}>{props.children}</ClientShell>;
}
