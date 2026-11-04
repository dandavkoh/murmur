import type { ParseKeys } from "i18next";
import { useTranslation } from "react-i18next";

export function StubPage({ titleKey }: { titleKey: ParseKeys }) {
  const { t } = useTranslation();
  return (
    <section>
      <h1 className="font-display text-2xl font-semibold">{t(titleKey)}</h1>
      <p className="mt-2 text-muted">{t("app.tagline")}</p>
    </section>
  );
}
