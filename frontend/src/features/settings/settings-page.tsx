import { Archive, Languages, LogOut, Mail } from "lucide-react";
import { useId, useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router";
import { Button } from "../../components/ui/button";
import { Card } from "../../components/ui/card";
import { Skeleton } from "../../components/ui/skeleton";
import { useToast } from "../../components/ui/toast";
import { ApiError } from "../../lib/api";
import { getLanguageChoice, type LanguageChoice, setLanguage } from "../../lib/i18n";
import { useLogout, useMe } from "../auth/auth";
import { useConfig } from "../upload/use-file-upload";
import { ApiTokens } from "./api-tokens";
import { usePatchSettings, useUserSettings } from "./settings";

const SECTION_TITLE = "flex items-center gap-2 font-display text-heading font-semibold";

function LanguagePicker() {
  const { t } = useTranslation();
  const id = useId();
  const [choice, setChoice] = useState<LanguageChoice>(getLanguageChoice);
  const options: { value: LanguageChoice; label: string }[] = [
    { value: "auto", label: t("settings.language.auto") },
    // Language names stay in their own language so they are recognisable in any UI language.
    { value: "en", label: "English" },
    { value: "de", label: "Deutsch" },
  ];
  return (
    <Card className="space-y-3">
      <h2 className={SECTION_TITLE}>
        <Languages className="size-5 text-primary" aria-hidden />
        <label htmlFor={id}>{t("settings.language.title")}</label>
      </h2>
      <select
        id={id}
        value={choice}
        onChange={(e) => {
          const next = e.target.value as LanguageChoice;
          setChoice(next);
          void setLanguage(next);
        }}
        className="min-h-11 w-full rounded-control border border-border bg-surface-2 px-4 text-base text-text hover:border-muted/60 focus-visible:border-primary focus-visible:outline-2"
      >
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </Card>
  );
}

function MailSetting({ email }: { email: string | null | undefined }) {
  const { t } = useTranslation();
  const toast = useToast();
  const id = useId();
  const settings = useUserSettings();
  const patch = usePatchSettings();
  const checked = patch.isPending
    ? Boolean(patch.variables.email_summary)
    : Boolean(settings.data?.email_summary);
  return (
    <Card className="space-y-3">
      <h2 className={SECTION_TITLE}>
        <Mail className="size-5 text-primary" aria-hidden />
        {t("settings.mail.title")}
      </h2>
      <div className="flex items-center justify-between gap-4">
        <label htmlFor={id} className="min-w-0">
          <span className="block font-medium">{t("settings.mail.toggle")}</span>
          <span className="block break-words text-sm text-muted">
            {email ? t("settings.mail.to", { email }) : t("settings.mail.noEmail")}
          </span>
        </label>
        <input
          id={id}
          type="checkbox"
          role="switch"
          aria-checked={checked}
          checked={checked}
          disabled={!email || settings.isPending || patch.isPending}
          onChange={(e) =>
            patch.mutate(
              { email_summary: e.target.checked },
              {
                onError: (err) =>
                  toast(err instanceof ApiError ? err.userMessage : t("errors.unknown"), "danger"),
              },
            )
          }
          className="switch"
        />
      </div>
    </Card>
  );
}

export function SettingsPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const me = useMe();
  const logout = useLogout();
  const config = useConfig();
  const retention = config.data?.audio_retention_days;

  return (
    <section className="space-y-4">
      <h1 className="font-display text-2xl font-semibold">{t("pages.settings")}</h1>
      <Card variant="aurora" className="space-y-4">
        <div>
          <p className="text-sm text-muted">{t("settings.signedInAs")}</p>
          <p className="font-semibold">{me.data?.display_name}</p>
          <p className="break-words text-sm text-muted">{me.data?.email ?? me.data?.username}</p>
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

      <LanguagePicker />
      {config.data?.mail_enabled && <MailSetting email={me.data?.email} />}

      {!config.isError && (
        <Card className="space-y-2">
          <h2 className={SECTION_TITLE}>
            <Archive className="size-5 text-primary" aria-hidden />
            {t("settings.retention.title")}
          </h2>
          {/* Placeholder keeps the cards below in place while /config loads. */}
          {retention === undefined ? (
            <Skeleton className="h-10" />
          ) : (
            <p className="text-sm text-muted">
              {retention > 0
                ? t("settings.retention.days", { count: retention })
                : t("settings.retention.forever")}
            </p>
          )}
        </Card>
      )}

      <ApiTokens />

      <p className="text-center text-sm text-muted">
        {t("settings.version", { version: __APP_VERSION__ })}
      </p>
    </section>
  );
}
