import { VolumeX } from "lucide-react";
import type { Ref } from "react";
import { useTranslation } from "react-i18next";

/** Sticky player below the app bar. Native controls: keyboard, screen reader and media keys for free. */
export function AudioBar({
  meetingId,
  audioRef,
  deleted,
  onTime,
}: {
  meetingId: string;
  audioRef: Ref<HTMLAudioElement>;
  /** The retention job removed the file: only the transcript is left. */
  deleted: boolean;
  onTime: (seconds: number) => void;
}) {
  const { t } = useTranslation();
  return (
    <div className="sticky top-[calc(3.5rem+env(safe-area-inset-top))] z-10 -mx-4 border-b border-border/60 bg-bg/80 px-4 py-2 backdrop-blur-xl">
      {deleted ? (
        <p className="flex items-center gap-2 text-sm text-muted">
          <VolumeX className="size-4 shrink-0" aria-hidden />
          {t("player.deleted")}
        </p>
      ) : (
        // biome-ignore lint/a11y/useMediaCaption: the transcript tab is the text version of this audio
        <audio
          ref={audioRef}
          controls
          preload="metadata"
          src={`/api/meetings/${encodeURIComponent(meetingId)}/audio`}
          aria-label={t("player.label")}
          onTimeUpdate={(e) => onTime(e.currentTarget.currentTime)}
          onSeeked={(e) => onTime(e.currentTarget.currentTime)}
          className="h-11 w-full"
        />
      )}
    </div>
  );
}
