import type { Metadata, Viewport } from "next";
import { Geist } from "next/font/google";
import "./globals.css";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: "NYC Restaurant Week Explorer",
  description:
    "Search, map and compare NYC Restaurant Week menus, prices and health grades, and see what changed from past seasons.",
  icons: {
    icon: `${process.env.PAGES_BASE_PATH ?? ""}/favicon.svg`,
    shortcut: `${process.env.PAGES_BASE_PATH ?? ""}/favicon.svg`,
  },
};

export const viewport: Viewport = {
  colorScheme: "light dark",
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#ffffff" },
    { media: "(prefers-color-scheme: dark)", color: "#1c1d20" },
  ],
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body
        className={geistSans.variable}
      >
        {children}
      </body>
    </html>
  );
}
