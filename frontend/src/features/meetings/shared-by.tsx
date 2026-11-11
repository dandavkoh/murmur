import { Users } from "lucide-react";
import { useTranslation } from "react-i18next";

/** Marks a meeting someone else shared with the current user (read-only). */
export function SharedBy({ name }: { name: string | null | undefined }) {
  const { t } = useTranslation();
  return (
    <span className="inline-flex items-center gap-1.5 text-accent">
      <Users className="size-3.5" aria-hidden />
      {name ? t("share.sharedBy", { name }) : t("share.sharedWithYou")}
    </span>
  );
}
