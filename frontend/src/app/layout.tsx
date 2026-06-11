import type { Metadata } from "next";
import { Inter } from "next/font/google";
import "./globals.css";
import { AuthProvider } from "@/context/AuthContext";
import { AppProvider } from "@/context/AppContext";
import { ChatHistoryProvider } from "@/context/ChatHistoryContext";
import { DashboardStateProvider } from "@/context/DashboardStateContext";

const inter = Inter({
  subsets: ["latin"],
  variable: "--font-inter",
});

export const metadata: Metadata = {
  title: "DataQuery AI — Intelligent SQL Assistant",
  description: "Enterprise AI chatbot with multi-database SQL intelligence",
  icons: {
    icon: "/logo.png",
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className={inter.className}>
        <AuthProvider>
          <AppProvider>
            <ChatHistoryProvider>
              <DashboardStateProvider>{children}</DashboardStateProvider>
            </ChatHistoryProvider>
          </AppProvider>
        </AuthProvider>
      </body>
    </html>
  );
}
