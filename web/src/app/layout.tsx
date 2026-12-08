import type { Metadata, Viewport } from "next";
import "./globals.css";
import { AuthProvider } from "@/components/AuthProvider";
import { DialerProvider } from "@/components/DialerContext";

export const viewport: Viewport = {
  themeColor: "#2563EB",
  width: "device-width",
  initialScale: 1,
  maximumScale: 5,
};

export const metadata: Metadata = {
  title: "PulseDesk CRM — Multi-Tenant Telecalling + WhatsApp Inbox",
  description: "Unified Telecalling CRM, Phone SIM Dialer, and WhatsApp Business Cloud API SaaS",
  manifest: "/manifest.json",
  appleWebApp: {
    capable: true,
    statusBarStyle: "black-translucent",
    title: "PulseDesk CRM",
  },
  icons: {
    icon: [
      { url: "/icons/icon-192.png", sizes: "192x192", type: "image/png" },
      { url: "/icons/icon-512.png", sizes: "512x512", type: "image/png" },
    ],
    apple: [{ url: "/apple-touch-icon.png", sizes: "180x180", type: "image/png" }],
  },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body className="antialiased text-slate-900 dark:text-slate-100 bg-slate-50 dark:bg-[#0B1120]">
        <AuthProvider>
          <DialerProvider>{children}</DialerProvider>
        </AuthProvider>
      </body>
    </html>
  );
}
