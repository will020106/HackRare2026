import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Genomic Triage Pipeline",
  description: "Ranked variant triage for rare disease — VEP, MyGene, weighted scoring",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
