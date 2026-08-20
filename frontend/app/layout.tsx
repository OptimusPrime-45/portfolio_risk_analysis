import type { Metadata, Viewport } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import "./globals.css";
import { Providers, themeInitScript } from "@/components/providers";
import { getSessionUser } from "@/lib/auth";

const sans = Geist({
  variable: "--font-app-sans",
  subsets: ["latin"],
  display: "swap",
});

const mono = Geist_Mono({
  variable: "--font-app-mono",
  subsets: ["latin"],
  display: "swap",
});

export const metadata: Metadata = {
  title: {
    default: "Portfolio Risk & Opportunity Engine",
    template: "%s · Portfolio Risk Engine",
  },
  description:
    "Explainable portfolio intelligence for wealth advisors: a prioritised, traceable action queue built from deterministic rules.",
  applicationName: "Portfolio Risk & Opportunity Engine",
  robots: { index: false, follow: false },
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#f6f7f9" },
    { media: "(prefers-color-scheme: dark)", color: "#090c13" },
  ],
};

/**
 * Root layout.
 *
 * The session is read here from the httpOnly cookie (`cookies()` is async in
 * Next.js 16) and handed to the client providers, so no component ever fetches
 * identity in the browser. `LayoutProps<"/">` is the generated route type.
 */
export default async function RootLayout({ children }: LayoutProps<"/">) {
  const session = await getSessionUser();

  return (
    <html
      lang="en"
      suppressHydrationWarning
      className={`${sans.variable} ${mono.variable} h-full`}
    >
      <head>
        {/* Applies the stored theme before first paint to avoid a flash. */}
        <script dangerouslySetInnerHTML={{ __html: themeInitScript }} />
      </head>
      <body className="min-h-full antialiased">
        <Providers session={session}>{children}</Providers>
      </body>
    </html>
  );
}
