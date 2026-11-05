import { useTranslation } from "react-i18next";
import { Navigate, Outlet } from "react-router";
import { Button } from "../../components/ui/button";
import { EmptyState } from "../../components/ui/empty-state";
import { Skeleton } from "../../components/ui/skeleton";
import { ApiError } from "../../lib/api";
import { useMe } from "./auth";

/** Route guard: renders children only for a signed-in user. */
export function RequireAuth() {
  const { t } = useTranslation();
  const me = useMe();

  if (me.isPending) {
    return (
      <div className="min-h-dvh p-6" role="status" aria-label={t("app.loading")}>
        <Skeleton className="mx-auto mt-24 h-12 w-48" />
      </div>
    );
  }
  if (me.error instanceof ApiError && me.error.status === 401) {
    return <Navigate to="/login" replace />;
  }
  if (me.isError) {
    return (
      <div className="grid min-h-dvh place-items-center p-6">
        <EmptyState
          title={t("auth.unreachableTitle")}
          description={me.error instanceof ApiError ? me.error.userMessage : t("errors.unknown")}
          action={<Button onClick={() => void me.refetch()}>{t("auth.retry")}</Button>}
        />
      </div>
    );
  }
  return <Outlet />;
}
