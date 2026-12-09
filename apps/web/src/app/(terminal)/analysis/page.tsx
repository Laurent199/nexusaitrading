import { Suspense } from "react";
import AnalysisClient from "@/components/analysis/AnalysisClient";

export default function AnalysisPage() {
  return (
    <Suspense fallback={<p className="text-sm text-nexus-muted">Loading…</p>}>
      <AnalysisClient />
    </Suspense>
  );
}
