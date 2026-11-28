"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const LINKS = [
  { href: "/", label: "Shop" },
  { href: "/orders", label: "Payments" },
] as const;

export default function NavLinks() {
  const path = usePathname();
  return (
    <div className="flex gap-1 rounded-xl bg-white/8 p-1 text-sm font-semibold">
      {LINKS.map((l) => {
        const active = path === l.href;
        return (
          <Link
            key={l.href}
            href={l.href}
            aria-current={active ? "page" : undefined}
            className={`rounded-lg px-3.5 py-1.5 ${
              active ? "bg-marigold text-[#1b2340]" : "text-white/75 hover:bg-white/10 hover:text-white"
            }`}
          >
            {l.label}
          </Link>
        );
      })}
    </div>
  );
}
