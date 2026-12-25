"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, AuthUser, logout, restoreSession } from "@/lib/auth";
import { getStoredLanguage, Language, storeLanguage, t } from "@/lib/i18n";

const NAV = [
  { href: "/dashboard", key: "dashboard" },
  { href: "/chat", key: "chat" },
  { href: "/agent", key: "agent" },
  { href: "/repositories", key: "repositories" },
  { href: "/models", key: "models" },
  { href: "/usage", key: "usage" },
  { href: "/settings", key: "settings" },
  { href: "/admin", key: "admin", adminOnly: true },
];

export default function Shell({ children, title }: { children: React.ReactNode; title?: string }) {
  const router = useRouter();
  const pathname = usePathname();
  const [user, setUser] = useState<AuthUser | null>(null);
  const [loading, setLoading] = useState(true);
  const [language, setLanguage] = useState<Language>("en");
  const [unread, setUnread] = useState(0);
  const [menuOpen, setMenuOpen] = useState(false);

  useEffect(() => {
    setLanguage(getStoredLanguage());
    const onChange = () => setLanguage(getStoredLanguage());
    window.addEventListener("opbrain-language", onChange);
    return () => window.removeEventListener("opbrain-language", onChange);
  }, []);

  useEffect(() => {
    let active = true;
    (async () => {
      const restored = await restoreSession();
      if (!active) return;
      if (!restored) {
        router.replace("/login");
        return;
      }
      setUser(restored);
      setLoading(false);
      try {
        const notifications = await api<{ read_at: string | null }[]>("/notifications?unread_only=true");
        if (active) setUnread(notifications.length);
      } catch {
        // Notification count is non-critical.
      }
    })();
    return () => { active = false; };
  }, [router]);

  async function handleLogout() {
    await logout();
    router.replace("/login");
  }

  function toggleLanguage() {
    const next: Language = language === "en" ? "bn" : "en";
    storeLanguage(next);
    setLanguage(next);
    api("/settings", { method: "PATCH", body: { language: next } }).catch(() => undefined);
  }

  if (loading || !user) {
    return <main className="min-h-screen px-6 py-16 text-slate-400">Loading workspace…</main>;
  }

  const navItems = NAV.filter((item) => !item.adminOnly || user.role === "super_admin");

  return (
    <div className="min-h-screen md:flex">
      <aside className="border-b border-white/10 bg-[#0d1426] md:min-h-screen md:w-60 md:shrink-0 md:border-b-0 md:border-r">
        <div className="flex items-center justify-between px-4 py-4">
          <Link href="/dashboard" className="font-bold tracking-wide">◈ {t(language, "brand")}</Link>
          <button className="rounded-lg border border-white/15 px-2 py-1 text-xs md:hidden" onClick={() => setMenuOpen(!menuOpen)} aria-label="Toggle menu">
            ☰
          </button>
        </div>
        <nav className={`${menuOpen ? "block" : "hidden"} space-y-1 px-3 pb-4 md:block`}>
          {navItems.map((item) => {
            const active = pathname === item.href;
            return (
              <Link
                key={item.href}
                href={item.href}
                onClick={() => setMenuOpen(false)}
                className={`block rounded-lg px-3 py-2 text-sm ${active ? "bg-violet-500/20 text-violet-100" : "text-slate-300 hover:bg-white/5"}`}
              >
                {t(language, item.key)}
              </Link>
            );
          })}
        </nav>
        <div className="hidden border-t border-white/10 px-4 py-4 text-xs text-slate-400 md:block">
          <div className="truncate" title={user.email}>{user.display_name || user.email}</div>
          <div className="mt-1 text-[11px] uppercase tracking-wide text-slate-500">{user.role.replace("_", " ")}</div>
          {unread > 0 && <div className="mt-2 rounded bg-violet-500/20 px-2 py-1 text-violet-100">{unread} unread notification(s)</div>}
        </div>
      </aside>
      <div className="min-w-0 flex-1">
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-white/10 px-4 py-3 md:px-8">
          <h1 className="text-lg font-semibold">{title ?? t(language, "brand")}</h1>
          <div className="flex items-center gap-2 text-xs">
            <button onClick={toggleLanguage} className="rounded-lg border border-white/15 px-3 py-1.5 hover:bg-white/5">
              {language === "en" ? "বাংলা" : "English"}
            </button>
            <button onClick={handleLogout} className="rounded-lg border border-white/15 px-3 py-1.5 hover:bg-white/5">
              {t(language, "signOut")}
            </button>
          </div>
        </header>
        <main className="px-4 py-6 md:px-8">{children}</main>
      </div>
    </div>
  );
}
