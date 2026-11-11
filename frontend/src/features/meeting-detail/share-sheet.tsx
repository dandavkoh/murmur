import { Check, UserPlus, X } from "lucide-react";
import { useId, useState } from "react";
import { useTranslation } from "react-i18next";
import { Input } from "../../components/ui/input";
import { Sheet } from "../../components/ui/modal";
import { Skeleton } from "../../components/ui/skeleton";
import { ApiError } from "../../lib/api";
import { useMe } from "../auth/auth";
import { useAddShare, useDirectory, useRemoveShare, useShares } from "./meeting-detail";

interface ShareSheetProps {
  meetingId: string;
  open: boolean;
  onClose: () => void;
}

/** Owner only: share the meeting read-only with directory users and revoke shares. */
export function ShareSheet({ meetingId, open, onClose }: ShareSheetProps) {
  const { t } = useTranslation();
  const listId = useId();
  const [term, setTerm] = useState("");
  const me = useMe();
  const shares = useShares(meetingId, open);
  const add = useAddShare(meetingId);
  const remove = useRemoveShare(meetingId);
  const shared = new Set(shares.data?.map((s) => s.username));
  const hits = useDirectory(term).filter((hit) => hit.username !== me.data?.username);
  const error = add.error ?? remove.error;
  // Shown inside the sheet: a toast would sit under the modal <dialog> and stay invisible.
  const errorText = error && (error instanceof ApiError ? error.userMessage : t("errors.unknown"));

  const close = () => {
    setTerm("");
    add.reset();
    remove.reset();
    onClose();
  };

  return (
    <Sheet open={open} onClose={close} title={t("share.title")}>
      <div className="flex flex-col gap-4 pb-3">
        <p className="text-sm text-muted">{t("share.intro")}</p>
        <Input
          type="search"
          autoComplete="off"
          label={t("share.searchLabel")}
          hint={t("share.searchHint")}
          value={term}
          onChange={(e) => setTerm(e.target.value)}
          data-autofocus
        />
        {hits.length > 0 && (
          <ul className="-mt-2 flex flex-col gap-1">
            {hits.map((hit) => {
              const already = shared.has(hit.username);
              return (
                <li key={hit.username}>
                  <button
                    type="button"
                    disabled={already || add.isPending}
                    onClick={() => {
                      remove.reset();
                      add.mutate(hit.username, { onSuccess: () => setTerm("") });
                    }}
                    className="flex min-h-11 w-full items-center gap-3 rounded-control px-3 py-2 text-left transition-colors hover:bg-surface-2 focus-visible:outline-2 disabled:pointer-events-none disabled:opacity-60"
                  >
                    {already ? (
                      <Check className="size-4 shrink-0 text-success" aria-hidden />
                    ) : (
                      <UserPlus className="size-4 shrink-0 text-primary" aria-hidden />
                    )}
                    <span className="min-w-0 flex-1">
                      <span className="block truncate font-medium">{hit.name}</span>
                      <span className="block truncate text-sm text-muted">
                        {hit.email ?? hit.username}
                      </span>
                    </span>
                    {already && <span className="text-xs text-muted">{t("share.already")}</span>}
                  </button>
                </li>
              );
            })}
          </ul>
        )}
        {errorText && (
          <p role="alert" className="text-sm text-danger">
            {errorText}
          </p>
        )}

        <section aria-labelledby={listId} className="space-y-2">
          <h3 id={listId} className="text-sm font-semibold">
            {t("share.listTitle")}
          </h3>
          {shares.isPending ? (
            <Skeleton className="h-11" />
          ) : shares.data?.length ? (
            <ul className="divide-y divide-border rounded-control border border-border">
              {shares.data.map((s) => (
                <li key={s.username} className="flex min-h-11 items-center gap-3 py-1 pr-1 pl-4">
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-medium">{s.display_name}</span>
                    <span className="block truncate text-sm text-muted">{s.username}</span>
                  </span>
                  <button
                    type="button"
                    aria-label={t("share.revokeFor", { name: s.display_name })}
                    disabled={remove.isPending}
                    onClick={() => {
                      add.reset();
                      remove.mutate(s.username);
                    }}
                    className="grid size-11 shrink-0 place-items-center rounded-full text-muted transition-colors hover:bg-surface-2 hover:text-danger disabled:opacity-50"
                  >
                    <X className="size-4" aria-hidden />
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted">{t("share.empty")}</p>
          )}
        </section>
      </div>
    </Sheet>
  );
}
