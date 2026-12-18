import "./globals.css";
import type { Metadata } from "next";
export const metadata: Metadata = { title: "OPBRAIN AI", description: "Autonomous AI software engineering workspace" };
export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body>{children}</body></html>;
}
