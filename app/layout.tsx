import type { Metadata } from "next";
import { headers } from "next/headers";
import "./globals.css";

export async function generateMetadata(): Promise<Metadata> {
  const requestHeaders = await headers();
  const host = requestHeaders.get("x-forwarded-host") ?? requestHeaders.get("host") ?? "localhost:3000";
  const protocol = requestHeaders.get("x-forwarded-proto") ?? (host.startsWith("localhost") ? "http" : "https");
  const metadataBase = new URL(`${protocol}://${host}`);

  return {
    metadataBase,
    title: "Apex Live — Formula Racing Dashboard",
    description:
      "A local-first, spoiler-safe live timing dashboard for Formula racing.",
    icons: {
      icon: "/favicon.svg",
      shortcut: "/favicon.svg",
    },
    openGraph: {
      title: "Apex Live",
      description: "Spoiler-safe race timing, synchronized with your broadcast.",
      images: [{ url: "/og.png", width: 1744, height: 912, alt: "Apex Live dashboard" }],
    },
    twitter: {
      card: "summary_large_image",
      title: "Apex Live",
      description: "Spoiler-safe race timing, synchronized with your broadcast.",
      images: ["/og.png"],
    },
  };
}

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="it">
      <body>{children}</body>
    </html>
  );
}
