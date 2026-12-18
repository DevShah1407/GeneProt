import type {Metadata} from "next";
import type {ReactNode} from "react";

export const metadata: Metadata = {
  title: "Research workspace",
  description: "Private, provisional GeneProt research workspace.",
  robots: {index: false, follow: false, noarchive: true},
  alternates: {canonical: null},
};

export default function WorkspaceLayout({children}: {children: ReactNode}) {
  return <div className="workspace-route">{children}</div>;
}
