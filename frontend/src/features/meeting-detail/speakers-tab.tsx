import { useQuery } from "@tanstack/react-query";
import { Play, Sparkles } from "lucide-react";
import { type FormEvent, useEffect, useId, useState } from "react";
import { useTranslation } from "react-i18next";
import { Button } from "../../components/ui/button";
import { Card } from "../../components/ui/card";
import { EmptyState } from "../../components/ui/empty-state";
import { Input } from "../../components/ui/input";
import { Skeleton } from "../../components/ui/skeleton";
import { SpeakerBadge } from "../../components/ui/speaker-badge";
import { useToast } from "../../components/ui/toast";
import { ApiError } from "../../lib/api";
import { speakerName } from "../../lib/speakers";
import { type Segment, type Speaker, searchDirectory, useSaveSpeakerName } from "./meeting-detail";

const DIRECTORY_MIN_CHARS = 2;
const DIRECTORY_DEBOUNCE_MS = 250;

/** Directory hits for what the user is typing. The list is a convenience: errors just mean no suggestions. */
function useDirectoryNames(term: string): string[] {
  const [debounced, setDebounced] = useState("");
  useEffect(() => {
    const id = setTimeout(() => setDebounced(term.trim()), DIRECTORY_DEBOUNCE_MS);
    return () => clearTimeout(id);
  }, [term]);
  const enabled = debounced.length >= DIRECTORY_MIN_CHARS;
  const { data } = useQuery({
    queryKey: ["directory", debounced],
    queryFn: ({ signal }) => searchDirectory(debounced, signal),
    enabled,
    staleTime: 5 * 60_000,
    retry: false,
  });
  return enabled ? (data?.map((hit) => hit.name) ?? []) : [];
}

interface SpeakersTabProps {
  meetingId: string;
  speakers: readonly Speaker[] | undefined;
  segments: readonly Segment[] | undefined;
  isLoading: boolean;
  /** Plays a few seconds of the speaker; null when the audio is gone. */
  onListen: ((seconds: number) => void) | null;
}

export function SpeakersTab({
  meetingId,
  speakers,
  segments,
  isLoading,
  onListen,
}: SpeakersTabProps) {
  const { t } = useTranslation();
  if (isLoading) return <Skeleton className="h-48" />;
  if (!speakers?.length) {
    return <EmptyState title={t("speakers.empty.title")} description={t("speakers.empty.body")} />;
  }
  return (
    <ul className="space-y-4">
      {speakers.map((speaker) => (
        <li key={`${speaker.label}:${speaker.name ?? ""}`}>
          <SpeakerCard
            meetingId={meetingId}
            speaker={speaker}
            sample={longestSegment(segments, speaker.label)}
            onListen={onListen}
          />
        </li>
      ))}
    </ul>
  );
}

/** The longest segment of a speaker: the same one the backend quotes first, and the best listening sample. */
function longestSegment(segments: readonly Segment[] | undefined, label: string) {
  return segments?.reduce<Segment | undefined>(
    (best, s) => (s.speaker === label && (!best || s.text.length > best.text.length) ? s : best),
    undefined,
  );
}

function SpeakerCard({
  meetingId,
  speaker,
  sample,
  onListen,
}: {
  meetingId: string;
  speaker: Speaker;
  sample: Segment | undefined;
  onListen: ((seconds: number) => void) | null;
}) {
  const { t } = useTranslation();
  const toast = useToast();
  const save = useSaveSpeakerName(meetingId);
  const [name, setName] = useState(speaker.name ?? "");
  const listId = useId();
  const hits = useDirectoryNames(name);
  const shownName = speakerName(speaker.label, { [speaker.label]: speaker.name });
  const suggestion = !speaker.name ? speaker.suggested_name : null;

  const submit = (value: string) =>
    save.mutate(
      { label: speaker.label, name: value.trim() || null },
      {
        onSuccess: () => toast(t("speakers.saved"), "success"),
        onError: (e) =>
          toast(e instanceof ApiError ? e.userMessage : t("errors.unknown"), "danger"),
      },
    );
  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    submit(name);
  };

  return (
    <Card className="space-y-4">
      <div className="flex items-center gap-3">
        <SpeakerBadge label={speaker.label} className="size-10 text-base" />
        <div className="min-w-0 flex-1">
          <p className="truncate font-display font-semibold">{shownName}</p>
          <p className="text-sm text-muted tabular-nums">
            {t("speakers.share", { percent: Math.round(speaker.share * 100) })}
          </p>
        </div>
        {onListen && sample && (
          <Button
            variant="ghost"
            aria-label={t("speakers.listen", { name: shownName })}
            onClick={() => onListen(sample.start_s)}
          >
            <Play className="size-4" aria-hidden />
            {t("speakers.listenShort")}
          </Button>
        )}
      </div>

      {speaker.quotes.length > 0 && (
        <ul className="space-y-1 border-l-2 border-border pl-3 text-sm text-muted">
          {speaker.quotes.map((q) => (
            <li key={q}>“{q}”</li>
          ))}
        </ul>
      )}

      {suggestion && (
        <div className="flex items-center gap-3 rounded-control border border-primary/30 bg-primary/10 p-3">
          <Sparkles className="size-4 shrink-0 text-primary" aria-hidden />
          <div className="min-w-0 flex-1 text-sm">
            <p className="font-semibold">{t("speakers.suggestion", { name: suggestion })}</p>
            {speaker.suggestion_reason && <p className="text-muted">{speaker.suggestion_reason}</p>}
          </div>
          <Button loading={save.isPending} onClick={() => submit(suggestion)}>
            {t("speakers.accept")}
          </Button>
        </div>
      )}

      <form onSubmit={onSubmit} className="flex items-end gap-2">
        <Input
          label={t("speakers.nameLabel")}
          value={name}
          maxLength={100}
          list={listId}
          autoComplete="off"
          onChange={(e) => setName(e.target.value)}
          className="flex-1"
        />
        <datalist id={listId}>
          {hits.map((hit) => (
            <option key={hit} value={hit} />
          ))}
        </datalist>
        <Button
          type="submit"
          loading={save.isPending}
          disabled={name.trim() === (speaker.name ?? "")}
        >
          {t("meetings.save")}
        </Button>
      </form>
      <p className="-mt-2 text-sm text-muted">{t("speakers.nameHint")}</p>
    </Card>
  );
}
