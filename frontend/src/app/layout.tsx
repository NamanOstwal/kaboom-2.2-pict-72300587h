import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "ContactSync CRM | Cross-CRM Contact Sync & Conflict Resolution",
  description:
    "Enterprise Cross-CRM Contact Graph, Evidence-Grounded Conflict Resolution, and HITL Governance Console.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <head>
        <link rel="preconnect" href="https://use.typekit.net" crossOrigin="anonymous" />
        <link rel="preconnect" href="https://p.typekit.net" crossOrigin="anonymous" />
        <link rel="stylesheet" href="https://use.typekit.net/zob2lpi.css" />
        <link
          rel="stylesheet"
          href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap"
        />
      </head>
      <body className="antialiased min-h-screen bg-[#fdfdfd] text-[#16121a] font-sans">
        {children}
      </body>
    </html>
  );
}
