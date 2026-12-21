import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "ISTQB CTFL v4.0.1 — RAG Study & Exam Workbench",
  description:
    "Strict Single-Source-of-Truth Verbatim Syllabus Reviewer and Official-Style Practice & Mock Exam Simulator grounded 100% in the uploaded ISTQB CTFL v4.0.1 PDF.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <head>
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link rel="preconnect" href="https://fonts.gstatic.com" crossOrigin="anonymous" />
        <link
          href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500;600&family=Plus+Jakarta+Sans:wght@400;500;600;700&family=Source+Serif+4:ital,opsz,wght@0,8..60,400;0,8..60,500;0,8..60,600;1,8..60,400&display=swap"
          rel="stylesheet"
        />
      </head>
      <body className="font-sans bg-cream-100 text-charcoal-900 overflow-x-hidden">
        {children}
      </body>
    </html>
  );
}
