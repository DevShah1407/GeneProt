import Link from "next/link";

import {BrandLockup} from "@/components/brand-mark";

export default function NotFound() {
  return (
    <main id="main-content" className="not-found">
      <Link className="brand-link" href="/"><BrandLockup /></Link>
      <div className="not-found-code">404 / UNREGISTERED</div>
      <div>
        <p className="eyebrow">Evidence register</p>
        <h1>Record not found</h1>
        <p>This address does not resolve to a registered surface or research record.</p>
        <Link className="primary-action" href="/" aria-label="Return to GeneProt">
          Return home <span aria-hidden="true">←</span>
        </Link>
      </div>
    </main>
  );
}
