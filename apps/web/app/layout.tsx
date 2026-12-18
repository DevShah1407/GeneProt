import type {Metadata} from "next";
import type {ReactNode} from "react";

import "./globals.css";

export const metadata: Metadata = {
  metadataBase: new URL("https://geneprot.local"),
  title: {
    default: "GeneProt · Inspectable variant evidence",
    template: "%s · GeneProt",
  },
  description:
    "Inspect provisional variant evidence with explicit denominators, provenance, and scientific limitations.",
  alternates: {canonical: "/"},
  robots: {index: true, follow: true},
  openGraph: {
    title: "GeneProt · Inspectable variant evidence",
    description: "Provisional research evidence with a visible analytical lineage.",
    type: "website",
    images: [{url: "/social-preview.svg", width: 1200, height: 630}],
  },
  icons: {icon: "/favicon.svg"},
};

export default function RootLayout({children}: Readonly<{children: ReactNode}>) {
  return (
    <html lang="en" data-scroll-behavior="smooth">
      <body><a className="skip-link" href="#main-content">Skip to main content</a>{children}</body>
    </html>
  );
}
