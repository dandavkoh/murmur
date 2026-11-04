import { Trash2 } from "lucide-react";
import { type ReactNode, useState } from "react";
import { useTranslation } from "react-i18next";
import { Button } from "../../components/ui/button";
import { Card } from "../../components/ui/card";
import { EmptyState } from "../../components/ui/empty-state";
import { Input } from "../../components/ui/input";
import { Dialog, Sheet } from "../../components/ui/modal";
import { Reveal } from "../../components/ui/motion";
import { ProgressRing } from "../../components/ui/progress-ring";
import { RecordButton } from "../../components/ui/record-button";
import { Skeleton } from "../../components/ui/skeleton";
import { SpeakerBadge } from "../../components/ui/speaker-badge";
import { Badge, type MeetingStatus, StatusChip } from "../../components/ui/status-chip";
import { useToast } from "../../components/ui/toast";

const STATUSES: MeetingStatus[] = [
  "recording",
  "uploading",
  "queued",
  "transcribing",
  "summarizing",
  "done",
  "failed",
];
const SWATCHES = ["primary", "accent", "warm", "success", "warning", "danger"] as const;
const SURFACES = ["bg", "surface", "surface-2", "border", "text", "muted"] as const;
const SPEAKERS = ["A", "B", "C", "D", "E", "F", "G", "H"] as const;

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="space-y-3">
      <h2 className="text-xs font-semibold tracking-widest text-muted uppercase">{title}</h2>
      {children}
    </section>
  );
}

export function UiDemo() {
  const { t } = useTranslation();
  const toast = useToast();
  const [recording, setRecording] = useState(false);
  const [loading, setLoading] = useState(false);
  const [sheet, setSheet] = useState(false);
  const [dialog, setDialog] = useState(false);
  const [progress, setProgress] = useState(0.62);

  const fakeSave = () => {
    setLoading(true);
    setTimeout(() => setLoading(false), 1500);
  };

  return (
    <div className="space-y-10">
      <header className="space-y-2">
        <h1 className="text-aurora font-display text-display font-extrabold">
          {t("uiDemo.title")}
        </h1>
        <p className="text-muted">{t("uiDemo.intro")}</p>
      </header>

      <Section title={t("uiDemo.colors")}>
        <div className="grid grid-cols-6 gap-2">
          {[...SURFACES, ...SWATCHES].map((name) => (
            <div key={name} className="space-y-1.5 text-center">
              <div
                className="aspect-square rounded-control border border-border"
                style={{ background: `var(--color-${name})` }}
              />
              <p className="truncate text-[10px] text-muted">{name}</p>
            </div>
          ))}
        </div>
        <div className="h-3 rounded-full bg-aurora shadow-glow" />
      </Section>

      <Section title={t("uiDemo.typography")}>
        <p className="font-display text-display font-extrabold">{t("uiDemo.sampleDisplay")}</p>
        <p className="font-display text-title font-bold">{t("uiDemo.sampleTitle")}</p>
        <p className="font-display text-heading font-semibold">{t("uiDemo.sampleHeading")}</p>
        <p>{t("uiDemo.sampleBody")}</p>
        <p className="text-sm text-muted">
          {t("uiDemo.sampleMuted")} · <span className="tabular-nums">00:42:17</span>
        </p>
      </Section>

      <Section title={t("uiDemo.buttons")}>
        <div className="flex flex-wrap gap-3">
          <Button onClick={() => toast(t("uiDemo.toastInfo"))}>{t("uiDemo.primary")}</Button>
          <Button variant="ghost">{t("uiDemo.ghost")}</Button>
          <Button variant="danger">
            <Trash2 className="size-4" aria-hidden />
            {t("uiDemo.danger")}
          </Button>
          <Button loading={loading} onClick={fakeSave}>
            {t("uiDemo.save")}
          </Button>
          <Button disabled>{t("uiDemo.disabled")}</Button>
        </div>
        <Button size="lg" className="w-full">
          {t("uiDemo.large")}
        </Button>
      </Section>

      <Section title={t("uiDemo.record")}>
        <div className="flex items-center gap-6">
          <RecordButton
            recording={recording}
            label={recording ? t("uiDemo.stopRecording") : t("uiDemo.startRecording")}
            onClick={() => setRecording((r) => !r)}
          />
          <p className="text-muted">
            {recording ? t("uiDemo.recordingNow") : t("uiDemo.tapToStart")}
          </p>
        </div>
      </Section>

      <Section title={t("uiDemo.cards")}>
        <div className="grid gap-3 sm:grid-cols-2">
          <Card>
            <p className="font-display font-semibold">{t("uiDemo.cardTitle")}</p>
            <p className="mt-1 text-sm text-muted">{t("uiDemo.cardBody")}</p>
          </Card>
          <Card interactive className="cursor-pointer">
            <p className="font-display font-semibold">{t("uiDemo.cardInteractive")}</p>
            <p className="mt-1 text-sm text-muted">{t("uiDemo.cardBody")}</p>
          </Card>
          <Card variant="aurora" className="sm:col-span-2">
            <p className="font-display font-semibold">{t("uiDemo.cardAurora")}</p>
            <p className="mt-1 text-sm text-muted">{t("uiDemo.cardBody")}</p>
          </Card>
        </div>
      </Section>

      <Section title={t("uiDemo.chips")}>
        <div className="flex flex-wrap gap-2">
          {STATUSES.map((s) => (
            <StatusChip key={s} status={s} />
          ))}
        </div>
        <div className="flex flex-wrap gap-2">
          <Badge tone="primary">{t("uiDemo.badge")}</Badge>
          <Badge>{t("uiDemo.badgeNeutral")}</Badge>
        </div>
      </Section>

      <Section title={t("uiDemo.inputs")}>
        <Input
          label={t("uiDemo.inputLabel")}
          hint={t("uiDemo.inputHint")}
          placeholder={t("uiDemo.inputPlaceholder")}
        />
        <Input
          label={t("uiDemo.inputErrorLabel")}
          error={t("uiDemo.inputError")}
          defaultValue="alice@"
        />
      </Section>

      <Section title={t("uiDemo.progress")}>
        <div className="flex items-center gap-5">
          <ProgressRing value={progress} label={t("uiDemo.progressLabel")} size={72}>
            {Math.round(progress * 100)}%
          </ProgressRing>
          <ProgressRing label={t("uiDemo.progressWorking")} size={48} />
          <Button
            variant="ghost"
            onClick={() => setProgress((p) => (p >= 1 ? 0.1 : Math.min(1, p + 0.2)))}
          >
            {t("uiDemo.advance")}
          </Button>
        </div>
      </Section>

      <Section title={t("uiDemo.loading")}>
        <Card className="flex items-center gap-4">
          <Skeleton className="size-12 shrink-0 rounded-full" />
          <div className="flex-1 space-y-2">
            <Skeleton className="h-4 w-2/3" />
            <Skeleton className="h-3 w-1/3" />
          </div>
        </Card>
      </Section>

      <Section title={t("uiDemo.speakers")}>
        <div className="flex flex-wrap gap-2">
          {SPEAKERS.map((s) => (
            <SpeakerBadge key={s} label={s} />
          ))}
        </div>
      </Section>

      <Section title={t("uiDemo.overlays")}>
        <div className="flex flex-wrap gap-3">
          <Button variant="ghost" onClick={() => setSheet(true)}>
            {t("uiDemo.openSheet")}
          </Button>
          <Button variant="ghost" onClick={() => setDialog(true)}>
            {t("uiDemo.openDialog")}
          </Button>
          <Button variant="ghost" onClick={() => toast(t("uiDemo.toastSuccess"), "success")}>
            {t("uiDemo.toastSuccessButton")}
          </Button>
          <Button variant="ghost" onClick={() => toast(t("uiDemo.toastError"), "danger")}>
            {t("uiDemo.toastErrorButton")}
          </Button>
        </div>
      </Section>

      <Section title={t("uiDemo.motion")}>
        <div className="space-y-2">
          {[0, 1, 2, 3].map((i) => (
            <Reveal key={i} index={i}>
              <Card className="py-3 text-sm">{t("uiDemo.staggerItem", { count: i + 1 })}</Card>
            </Reveal>
          ))}
        </div>
      </Section>

      <Section title={t("uiDemo.empty")}>
        <Card>
          <EmptyState
            title={t("uiDemo.emptyTitle")}
            description={t("uiDemo.emptyBody")}
            action={<Button>{t("uiDemo.emptyAction")}</Button>}
          />
        </Card>
      </Section>

      <Sheet open={sheet} onClose={() => setSheet(false)} title={t("uiDemo.sheetTitle")}>
        <p className="text-muted">{t("uiDemo.sheetBody")}</p>
        <Button className="mt-4 mb-2 w-full" onClick={() => setSheet(false)}>
          {t("uiDemo.done")}
        </Button>
      </Sheet>
      <Dialog
        open={dialog}
        onClose={() => setDialog(false)}
        title={t("uiDemo.dialogTitle")}
        description={t("uiDemo.dialogBody")}
      >
        <div className="flex justify-end gap-3 pt-2 pb-3">
          <Button variant="ghost" onClick={() => setDialog(false)}>
            {t("uiDemo.ghost")}
          </Button>
          <Button variant="danger" onClick={() => setDialog(false)}>
            {t("uiDemo.danger")}
          </Button>
        </div>
      </Dialog>
    </div>
  );
}
