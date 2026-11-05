import { useQuery } from "@tanstack/react-query";
import { LayoutList, Mic, Settings, Upload } from "lucide-react";
import { useTranslation } from "react-i18next";
import { NavLink, Outlet, useLocation } from "react-router";
import { RecorderGuard } from "../features/recorder/recorder-guard";
import { RecordingIndicator } from "../features/recorder/recording-indicator";
import { api } from "../lib/api";
import type { components } from "../lib/api-types";
import { PwaHints } from "./pwa-hints";
import { AppBar } from "./ui/app-bar";
import { AuroraBackground } from "./ui/aurora-background";
import { BottomNav, type NavItem } from "./ui/bottom-nav";
import { PageTransition } from "./ui/motion";

type Health = components["schemas"]["HealthOut"];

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
  const { pathname } = useLocation();
  const items: NavItem[] = [
    { to: "/", label: t("nav.home"), icon: LayoutList },
    { to: "/record", label: t("nav.record"), icon: Mic, primary: true },
    { to: "/upload", label: t("nav.upload"), icon: Upload },
  ];
  return (
    <div className="relative isolate min-h-dvh">
      <AuroraBackground />
      <AppBar
        trailing={
          <NavLink
            to="/settings"
            aria-label={t("nav.settings")}
            className="grid size-11 place-items-center rounded-full text-muted transition-colors hover:bg-surface-2 hover:text-text aria-[current=page]:bg-surface-2 aria-[current=page]:text-text"
          >
            <Settings className="size-5" aria-hidden />
          </NavLink>
        }
      />
      <RecordingIndicator />
      <PwaHints />
      <main className="mx-auto max-w-2xl space-y-4 px-4 pt-6 pb-[calc(7.5rem+env(safe-area-inset-bottom))]">
        <PageTransition key={pathname}>
          <Outlet />
        </PageTransition>
        <ApiStatus />
      </main>
      <BottomNav items={items} ariaLabel={t("nav.label")} />
      <RecorderGuard />
    </div>
  );
}
