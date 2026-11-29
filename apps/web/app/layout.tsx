import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Thermal Atlas — Parking Infrastructure & Urban Heat",
  description:
    "A reproducible geospatial research workspace for mapped surface parking, satellite temperature, and urban vegetation.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className="h-full antialiased">
      <body className="min-h-full flex flex-col">{children}</body>
    </html>
  );
}
