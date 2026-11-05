import { Check, Copy, ExternalLink, KeyRound, Plus, Trash2, TriangleAlert } from "lucide-react";
import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";
import { Button } from "../../components/ui/button";
import { Card } from "../../components/ui/card";
import { Input } from "../../components/ui/input";
import { Dialog } from "../../components/ui/modal";
import { Skeleton } from "../../components/ui/skeleton";
import { useToast } from "../../components/ui/toast";
import { ApiError } from "../../lib/api";
import { formatDate } from "../../lib/format";
import { type ApiToken, useCreateToken, useRevokeToken, useTokens } from "./settings";

function TokenRow({ token, onRevoke }: { token: ApiToken; onRevoke: () => void }) {
  const { t } = useTranslation();
  return (
    <li className="flex items-start gap-3 py-3">
      <div className="min-w-0 flex-1">
        <p className="truncate font-semibold">{token.name}</p>
        <p className="font-mono text-sm text-muted">{token.prefix}…</p>
        <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-2 text-sm text-muted">
          <dt>{t("tokens.created")}</dt>
          <dd>{formatDate(token.created_at)}</dd>
          <dt>{t("tokens.lastUsed")}</dt>
          <dd>{token.last_used_at ? formatDate(token.last_used_at) : t("tokens.never")}</dd>
          <dt>{t("tokens.expires")}</dt>
          <dd>{formatDate(token.expires_at)}</dd>
        </dl>
      </div>
      <button
        type="button"
        onClick={onRevoke}
        aria-label={t("tokens.revokeFor", { name: token.name })}
        className="grid size-11 shrink-0 place-items-center rounded-full text-muted transition-colors hover:bg-surface-2 hover:text-danger"
      >
        <Trash2 className="size-5" aria-hidden />
      </button>
    </li>
  );
}

/** Shows the plaintext exactly once; it lives only in this component's state until "Done". */
function NewTokenDialog({ token, onClose }: { token: string | null; onClose: () => void }) {
  const { t } = useTranslation();
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(token ?? "");
      setCopied(true);
    } catch {
      setCopied(false);
    }
  };
  const close = () => {
    setCopied(false);
    onClose();
  };
  return (
    <Dialog open={token !== null} onClose={close} title={t("tokens.newTitle")}>
      <div className="space-y-4">
        <p className="flex gap-2 rounded-control bg-warning/10 p-3 text-sm">
          <TriangleAlert className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
          {t("tokens.newWarning")}
        </p>
        <Input
          label={t("tokens.newLabel")}
          value={token ?? ""}
          readOnly
          className="font-mono"
          onFocus={(e) => e.currentTarget.select()}
        />
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="ghost" onClick={copy} data-autofocus>
            {copied ? (
              <Check className="size-4" aria-hidden />
            ) : (
              <Copy className="size-4" aria-hidden />
            )}
            {copied ? t("tokens.copied") : t("tokens.copy")}
          </Button>
          <Button onClick={close}>{t("tokens.done")}</Button>
        </div>
        <p className="sr-only" role="status">
          {copied ? t("tokens.copied") : ""}
        </p>
      </div>
    </Dialog>
  );
}

export function ApiTokens() {
  const { t } = useTranslation();
  const toast = useToast();
  const tokens = useTokens();
  const create = useCreateToken();
  const revoke = useRevokeToken();
  const [name, setName] = useState("");
  const [plaintext, setPlaintext] = useState<string | null>(null);
  const [revoking, setRevoking] = useState<ApiToken | null>(null);

  const fail = (err: unknown) =>
    toast(err instanceof ApiError ? err.userMessage : t("errors.unknown"), "danger");

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) return;
    create.mutate(trimmed, {
      onSuccess: (created) => {
        setName("");
        setPlaintext(created.token);
      },
      onError: fail,
    });
  };

  return (
    <Card className="space-y-4">
      <div>
        <h2 className="flex items-center gap-2 font-display text-heading font-semibold">
          <KeyRound className="size-5 text-primary" aria-hidden />
          {t("tokens.title")}
        </h2>
        <p className="mt-1 text-sm text-muted">{t("tokens.intro")}</p>
        <a
          href="/docs"
          target="_blank"
          rel="noopener noreferrer"
          className="mt-2 inline-flex min-h-11 items-center gap-1.5 text-sm font-semibold text-text underline decoration-primary decoration-2 underline-offset-4 hover:decoration-accent"
        >
          {t("tokens.docs")}
          <ExternalLink className="size-4 text-primary" aria-hidden />
        </a>
      </div>

      {tokens.isPending ? (
        <Skeleton className="h-20" />
      ) : tokens.isError ? (
        <p className="text-sm text-danger">{t("tokens.loadError")}</p>
      ) : tokens.data.length === 0 ? (
        <p className="text-sm text-muted">{t("tokens.empty")}</p>
      ) : (
        <ul className="divide-y divide-border" aria-label={t("tokens.list")}>
          {tokens.data.map((token) => (
            <TokenRow key={token.id} token={token} onRevoke={() => setRevoking(token)} />
          ))}
        </ul>
      )}

      <form onSubmit={submit} className="flex flex-col gap-3 sm:flex-row sm:items-end">
        <Input
          label={t("tokens.nameLabel")}
          placeholder={t("tokens.namePlaceholder")}
          value={name}
          onChange={(e) => setName(e.target.value)}
          maxLength={100}
          required
          className="flex-1"
        />
        <Button type="submit" loading={create.isPending}>
          <Plus className="size-4" aria-hidden />
          {t("tokens.create")}
        </Button>
      </form>

      <NewTokenDialog
        token={plaintext}
        onClose={() => {
          setPlaintext(null);
          // The mutation result holds the plaintext too; drop it from the mutation cache.
          create.reset();
        }}
      />
      <Dialog
        open={revoking !== null}
        onClose={() => setRevoking(null)}
        title={t("tokens.revokeTitle")}
        description={t("tokens.revokeBody", { name: revoking?.name ?? "" })}
      >
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="ghost" onClick={() => setRevoking(null)}>
            {t("tokens.cancel")}
          </Button>
          <Button
            variant="danger"
            loading={revoke.isPending}
            onClick={() =>
              revoking &&
              revoke.mutate(revoking.id, {
                onSuccess: () => {
                  setRevoking(null);
                  toast(t("tokens.revoked"), "success");
                },
                onError: (err) => {
                  setRevoking(null);
                  fail(err);
                },
              })
            }
          >
            {t("tokens.revoke")}
          </Button>
        </div>
      </Dialog>
    </Card>
  );
}
