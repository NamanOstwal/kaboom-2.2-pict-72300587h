import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Kaboom | Cross-CRM Contact Sync & Conflict Resolution",
  description:
    "Event-driven Hexagonal Cross-CRM contact sync console with dry-run diffs, HITL review queue, and evidence-grounded provenance.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="antialiased min-h-screen bg-slate-50 text-slate-900">
        {children}
      </body>
    </html>
  );
}
