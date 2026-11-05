import { Pencil, Search, Trash2, Upload } from "lucide-react";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router";
import { Button } from "../../components/ui/button";
import { EmptyState } from "../../components/ui/empty-state";
import { Input } from "../../components/ui/input";
import { Dialog, Sheet } from "../../components/ui/modal";
import { Reveal } from "../../components/ui/motion";
import { RecordButton } from "../../components/ui/record-button";
import { Skeleton } from "../../components/ui/skeleton";
import { useToast } from "../../components/ui/toast";
import { ApiError } from "../../lib/api";
import { MeetingCard } from "./meeting-card";
import {
  groupByAge,
  type Meeting,
  useDeleteMeeting,
  useMeetings,
  useRenameMeeting,
} from "./meetings";

const SEARCH_DEBOUNCE_MS = 300;
const SEARCH_MAX_LENGTH = 100;
const SCROLL_PREFETCH_PX = 600;
const STAGGER_LIMIT = 10;
const SKELETON_COUNT = 5;

function useDebounced(value: string, delayMs: number): string {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const id = setTimeout(() => setDebounced(value), delayMs);
    return () => clearTimeout(id);
  }, [value, delayMs]);
  return debounced;
}

type Mode = "menu" | "rename" | "delete";

export function MeetingsPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const toast = useToast();
  const [input, setInput] = useState("");
  const search = useDebounced(input.trim(), SEARCH_DEBOUNCE_MS);
  const query = useMeetings(search);
  const [target, setTarget] = useState<Meeting | null>(null);
  const [mode, setMode] = useState<Mode | null>(null);
  const [title, setTitle] = useState("");
  const rename = useRenameMeeting();
  const remove = useDeleteMeeting();

  const { hasNextPage, isFetchingNextPage, isFetchNextPageError, fetchNextPage } = query;
  const sentinel = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = sentinel.current;
    // After a failed page the user retries with the button; no automatic loop while the sentinel stays visible.
    if (!el || !hasNextPage || isFetchNextPageError) return;
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry?.isIntersecting && !isFetchingNextPage) void fetchNextPage();
      },
      { rootMargin: `${SCROLL_PREFETCH_PX}px` },
    );
    observer.observe(el);
    return () => observer.disconnect();
  }, [hasNextPage, isFetchingNextPage, isFetchNextPageError, fetchNextPage]);

  const items = query.data?.pages.flatMap((p) => p.items) ?? [];
  const groups = groupByAge(items);
  const close = () => setMode(null);
  const openMenu = (m: Meeting) => {
    setTarget(m);
    setMode("menu");
  };
  // Errors show inside the dialog: a toast would sit under the modal <dialog> and stay invisible.
  const errorText = (e: unknown) =>
    e ? (e instanceof ApiError ? e.userMessage : t("errors.unknown")) : null;
  const renameError = errorText(rename.error);
  const deleteError = errorText(remove.error);

  const submitRename = (e: FormEvent) => {
    e.preventDefault();
    const next = title.trim();
    if (!target || !next) return;
    rename.mutate(
      { id: target.id, title: next },
      {
        onSuccess: () => {
          close();
          toast(t("meetings.renamed"), "success");
        },
      },
    );
  };
  const confirmDelete = () => {
    if (!target) return;
    remove.mutate(target.id, {
      onSuccess: () => {
        close();
        toast(t("meetings.deleted"), "success");
      },
    });
  };

  const showEmpty = query.isSuccess && items.length === 0;

  return (
    <section className="space-y-5">
      <div className="flex items-center justify-between gap-3">
        <h1 className="font-display text-2xl font-semibold">{t("pages.home")}</h1>
        <Link
          to="/upload"
          className="inline-flex min-h-11 shrink-0 items-center gap-2 whitespace-nowrap rounded-control border border-border bg-surface-2/60 px-4 text-sm font-semibold hover:bg-surface-2"
        >
          <Upload className="size-4" aria-hidden />
          {t("meetings.uploadFile")}
        </Link>
      </div>

      <div className="relative">
        <Search
          className="pointer-events-none absolute top-1/2 left-4 size-4 -translate-y-1/2 text-muted"
          aria-hidden
        />
        <input
          type="search"
          maxLength={SEARCH_MAX_LENGTH}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          aria-label={t("meetings.search")}
          placeholder={t("meetings.search")}
          className="min-h-11 w-full rounded-control border border-border bg-surface-2 pr-4 pl-10 text-base text-text placeholder:text-muted focus-visible:border-primary focus-visible:outline-2"
        />
      </div>

      {query.isPending && (
        <div className="space-y-3" role="status" aria-label={t("app.loading")}>
          {Array.from({ length: SKELETON_COUNT }, (_, i) => (
            // biome-ignore lint/suspicious/noArrayIndexKey: static placeholders
            <Skeleton key={i} className="h-24 rounded-card" />
          ))}
        </div>
      )}

      {query.isError && !query.data && (
        <EmptyState
          title={t("meetings.loadError")}
          description={query.error instanceof ApiError ? query.error.userMessage : undefined}
          action={<Button onClick={() => void query.refetch()}>{t("auth.retry")}</Button>}
        />
      )}

      {showEmpty && !search && (
        <EmptyState
          title={t("meetings.empty.title")}
          description={t("meetings.empty.body")}
          action={<RecordButton label={t("nav.record")} onClick={() => void navigate("/record")} />}
        />
      )}
      {showEmpty && search && (
        <EmptyState
          icon={<Search className="size-8 text-muted" aria-hidden />}
          title={t("meetings.noResults.title")}
          description={t("meetings.noResults.body", { query: search })}
        />
      )}

      {groups.map(({ group, items: groupItems }) => (
        <div key={group} className="space-y-3">
          <h2 className="text-sm font-semibold tracking-wide text-muted uppercase">
            {t(`meetings.groups.${group}`)}
          </h2>
          {/* content-visibility skips layout and paint of off-screen cards, so 200+ stay cheap.
              It clips to the <li>, so the <li> carries padding for the card shadow and hover lift. */}
          <ul className="-m-2">
            {groupItems.map((m, i) => (
              <li
                key={m.id}
                className="p-2 [contain-intrinsic-size:auto_7.5rem] [content-visibility:auto]"
              >
                <Reveal index={Math.min(i, STAGGER_LIMIT)}>
                  <MeetingCard meeting={m} onOpenMenu={openMenu} />
                </Reveal>
              </li>
            ))}
          </ul>
        </div>
      ))}

      {hasNextPage && <div ref={sentinel} aria-hidden className="h-px" />}
      {isFetchingNextPage && <Skeleton className="h-24 rounded-card" />}
      {isFetchNextPageError && (
        <Button variant="ghost" className="w-full" onClick={() => void fetchNextPage()}>
          {t("meetings.loadMore")}
        </Button>
      )}

      <Sheet open={mode === "menu"} onClose={close} title={target?.title ?? ""}>
        <div className="flex flex-col gap-2 pb-3">
          <Button
            variant="ghost"
            className="justify-start"
            onClick={() => {
              rename.reset();
              setTitle(target?.title ?? "");
              setMode("rename");
            }}
          >
            <Pencil className="size-4" aria-hidden />
            {t("meetings.rename")}
          </Button>
          <Button
            variant="ghost"
            className="justify-start"
            onClick={() => {
              remove.reset();
              setMode("delete");
            }}
          >
            <Trash2 className="size-4" aria-hidden />
            {t("meetings.delete")}
          </Button>
        </div>
      </Sheet>

      <Sheet open={mode === "rename"} onClose={close} title={t("meetings.rename")}>
        <form onSubmit={submitRename} className="flex flex-col gap-4 pb-3">
          <Input
            label={t("meetings.titleLabel")}
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            maxLength={200}
            data-autofocus
            required
          />
          {renameError && (
            <p role="alert" className="text-sm text-danger">
              {renameError}
            </p>
          )}
          <Button type="submit" loading={rename.isPending} disabled={!title.trim()}>
            {t("meetings.save")}
          </Button>
        </form>
      </Sheet>

      <Dialog
        open={mode === "delete"}
        onClose={close}
        title={t("meetings.deleteTitle")}
        description={t("meetings.deleteBody", { title: target?.title ?? "" })}
      >
        {deleteError && (
          <p role="alert" className="pb-3 text-sm text-danger">
            {deleteError}
          </p>
        )}
        <div className="flex justify-end gap-2 pb-3">
          <Button variant="ghost" onClick={close}>
            {t("meetings.cancel")}
          </Button>
          <Button variant="danger" loading={remove.isPending} onClick={confirmDelete}>
            {t("meetings.delete")}
          </Button>
        </div>
      </Dialog>
    </section>
  );
}
