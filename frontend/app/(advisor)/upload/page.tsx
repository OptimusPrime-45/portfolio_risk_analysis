import type { Metadata } from "next";
import { UploadView } from "./upload-view";

export const metadata: Metadata = {
  title: "Upload CAS",
  description: "Ingest a holdings file and read its row-level validation report.",
};

/**
 * README section 12.9 / section 6.1 STEP 1. The point of this screen is that
 * bad rows are *reported*, not silently dropped.
 */
export default function UploadPage() {
  return <UploadView />;
}
