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
      "A real-data Formula racing timing wall with leaderboard, gaps, sectors, weather, and Race Control.",
    icons: {
      icon: "/favicon.svg",
      shortcut: "/favicon.svg",
    },
    openGraph: {
      title: "Apex Live",
      description: "Real-data race timing focused on the essentials.",
      images: [
        {
          url: "/apex-live-official-dashboard.png",
          width: 1280,
          height: 720,
          alt: "Apex Live timing wall",
        },
      ],
    },
    twitter: {
      card: "summary_large_image",
      title: "Apex Live",
      description: "Real-data race timing focused on the essentials.",
      images: ["/apex-live-official-dashboard.png"],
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
