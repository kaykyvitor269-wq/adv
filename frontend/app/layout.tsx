import type { Metadata, Viewport } from "next";
import "./globals.css";
import Shell from "@/components/Shell";
import { LotteryProvider } from "@/lib/lottery";

export const metadata: Metadata = {
  title: "LotoMind AI",
  description: "Inteligência estatística para loterias brasileiras com dados oficiais da Caixa.",
};
export const viewport: Viewport = { themeColor: "#08090b", width: "device-width", initialScale: 1 };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="pt-BR">
      <body>
        <LotteryProvider><Shell>{children}</Shell></LotteryProvider>
      </body>
    </html>
  );
}
