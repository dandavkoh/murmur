import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { NavLink, Outlet } from "react-router";
import { api } from "../lib/api";
import type { components } from "../lib/api-types";

type Health = components["schemas"]["HealthOut"];

const NAV = [
  { to: "/", key: "nav.home" },
  { to: "/record", key: "nav.record" },
  { to: "/upload", key: "nav.upload" },
  { to: "/settings", key: "nav.settings" },
] as const;

function ApiStatus() {
  const { t } = useTranslation();
  const { isSuccess, isError } = useQuery({
    queryKey: ["health"],
    queryFn: () => api<Health>("/health"),
    refetchInterval: 30_000,
  });
  if (!isSuccess && !isError) return null;
  return (
    <p className="text-sm text-muted" role="status">
      {t("status.api")}: {isSuccess ? t("status.ok") : t("status.down")}
    </p>
  );
}

export function Shell() {
  const { t } = useTranslation();
  return (
    <div className="mx-auto flex min-h-dvh max-w-2xl flex-col px-4 pt-[env(safe-area-inset-top)]">
      <header className="py-4">
        <span className="bg-gradient-to-br from-primary via-accent to-warm bg-clip-text font-display text-xl font-bold text-transparent">
          Murmur
        </span>
      </header>
      <main className="flex-1 space-y-4">
        <Outlet />
        <ApiStatus />
      </main>
      <nav className="flex justify-around border-t border-border py-2 pb-[max(0.5rem,env(safe-area-inset-bottom))]">
        {NAV.map(({ to, key }) => (
          <NavLink
            key={to}
            to={to}
            className="min-h-11 min-w-11 px-3 py-2 text-sm text-muted focus-visible:outline-2 focus-visible:outline-primary aria-[current=page]:text-text"
          >
            {t(key)}
          </NavLink>
        ))}
      </nav>
    </div>
  );
}
