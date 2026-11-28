import type { Metadata } from "next";
import Link from "next/link";
import { Bricolage_Grotesque, Geist_Mono } from "next/font/google";
import Logo from "@/components/Logo";
import NavLinks from "@/components/NavLinks";
import "./globals.css";

const bricolage = Bricolage_Grotesque({ variable: "--font-bricolage", subsets: ["latin"] });
const geistMono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "Duka",
  description: "A small shop for testing the PayGate M-Pesa gateway end to end.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${bricolage.variable} ${geistMono.variable} h-full antialiased`}>
      {/* On large, tall-enough screens the app fits the window exactly; panels scroll inside instead of the page. */}
      <body className="flex min-h-full flex-col fit:h-dvh fit:overflow-hidden">
        <header className="mx-auto w-full max-w-7xl px-4 pt-4 sm:px-6">
          <nav className="flex items-center gap-3 rounded-2xl bg-bar py-2.5 pr-2.5 pl-3 text-white shadow-float">
            <Link href="/" className="flex items-center gap-2.5 rounded-lg pr-2">
              <Logo />
              <span className="text-xl font-extrabold tracking-tight">Duka</span>
            </Link>
            <span className="hidden text-sm text-white/55 md:inline">a PayGate test shop</span>
            <div className="ml-auto">
              <NavLinks />
            </div>
          </nav>
        </header>
        <main className="mx-auto flex w-full max-w-7xl min-h-0 flex-1 flex-col px-4 py-5 sm:px-6">{children}</main>
      </body>
    </html>
  );
}
