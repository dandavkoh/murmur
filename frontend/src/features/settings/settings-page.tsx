import { LogOut } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router";
import { Button } from "../../components/ui/button";
import { Card } from "../../components/ui/card";
import { useLogout, useMe } from "../auth/auth";

export function SettingsPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const me = useMe();
  const logout = useLogout();

  return (
    <section className="space-y-4">
      <h1 className="font-display text-2xl font-semibold">{t("pages.settings")}</h1>
      <Card className="space-y-4">
        <div>
          <p className="text-sm text-muted">{t("settings.signedInAs")}</p>
          <p className="font-semibold">{me.data?.display_name}</p>
          <p className="text-sm text-muted">{me.data?.email ?? me.data?.username}</p>
        </div>
        <Button
          variant="ghost"
          loading={logout.isPending}
          onClick={() => logout.mutate(undefined, { onSettled: () => void navigate("/login") })}
        >
          <LogOut className="size-4" aria-hidden />
          {t("settings.logout")}
        </Button>
      </Card>
    </section>
  );
}
