import Link from "next/link";
import {notFound} from "next/navigation";
import {BrandLockup} from "@/components/brand-mark";

export function RunUnavailable({reason}: {reason: "not_found" | "unavailable"}) {
  if (reason === "not_found") notFound();
  return <main id="main-content" className="workspace-unavailable">
    <Link className="brand-link" href="/"><BrandLockup /></Link>
    <div><p className="eyebrow">Connection unavailable</p><h1>Evidence could not be loaded.</h1>
      <p>The local API is unavailable. Your saved run has not been replaced or changed. Check that the local application is running, then reload this page.</p>
      <Link className="primary-action" href="/">Return to GeneProt</Link>
    </div>
  </main>;
}
