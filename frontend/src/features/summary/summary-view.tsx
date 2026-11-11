import { Copy, FileText, Mail, RefreshCw, TextQuote } from "lucide-react";
import { type ReactNode, useState } from "react";
import { useTranslation } from "react-i18next";
import { Button } from "../../components/ui/button";
import { Dialog } from "../../components/ui/modal";
import { Reveal } from "../../components/ui/motion";
import { Skeleton } from "../../components/ui/skeleton";
import { useToast } from "../../components/ui/toast";
import { ApiError } from "../../lib/api";
import { formatDuration } from "../../lib/format";
import { replaceSpeakerRefs, type SpeakerNames } from "../../lib/speakers";
import { useConfig } from "../upload/use-file-upload";
import { Markdown } from "./markdown";
import {
  parseRef,
  protocolText,
  type Section,
  type SummaryContent,
  useRegenerate,
  useSendMail,
  useSummary,
} from "./summary";

/** Meeting ids whose minutes were already revealed in this session: the animation plays once. */
const revealed = new Set<string>();

interface Props {
  meetingId: string;
  title: string;
  names: SpeakerNames;
  /** Segment idx → start second; a reference without a known segment gets no chip. */
  starts: ReadonlyMap<number, number>;
  onJump: (segmentIdx: number) => void;
  /** Shared meeting (viewer): everything except regenerating the minutes. */
  readOnly?: boolean;
}

export function SummaryView({ meetingId, title, names, starts, onJump, readOnly }: Props) {
  const { t } = useTranslation();
  const { data, isPending, error } = useSummary(meetingId, true);
  const [animate] = useState(() => !revealed.has(meetingId));
  if (animate && data) revealed.add(meetingId);

  if (isPending) return <Skeleton className="h-40" />;
  if (error || !data) {
    return (
      <p className="py-8 text-center text-muted">
        {error instanceof ApiError ? error.userMessage : t("errors.unknown")}
      </p>
    );
  }
  const c = data.content;
  const n = (s: string) => replaceSpeakerRefs(s, names);
  const chips = (refs: readonly string[]) => <Chips refs={refs} starts={starts} onJump={onJump} />;
  const none = (s: Section) => t(`summary.empty.${s}`);

  const sections: { id: Section; body: ReactNode }[] = [
    {
      id: "summary",
      body: c.summary.trim() ? <Markdown text={n(c.summary)} /> : <Empty text={none("summary")} />,
    },
    {
      id: "topics",
      body: c.topics.length ? (
        <List>
          {c.topics.map((x) => (
            <Entry key={`${x.title}|${x.refs.join()}`} refs={chips(x.refs)}>
              <p className="font-semibold">{n(x.title)}</p>
              {x.summary && <p className="text-muted">{n(x.summary)}</p>}
            </Entry>
          ))}
        </List>
      ) : (
        <Empty text={none("topics")} />
      ),
    },
    { id: "decisions", body: items(c.decisions, n, chips, none("decisions")) },
    {
      id: "tasks",
      body: c.tasks.length ? (
        <List>
          {c.tasks.map((x) => (
            <Entry key={`${x.text}|${x.refs.join()}`} refs={chips(x.refs)}>
              <p className="font-semibold">{n(x.text)}</p>
              <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
                <dt className="text-muted">{t("summary.owner")}</dt>
                <dd className={x.owner ? "" : "text-muted"}>
                  {x.owner ? n(x.owner) : t("summary.noOwner")}
                </dd>
                <dt className="text-muted">{t("summary.due")}</dt>
                <dd className={x.due ? "" : "text-muted"}>{x.due || t("summary.noDue")}</dd>
              </dl>
            </Entry>
          ))}
        </List>
      ) : (
        <Empty text={none("tasks")} />
      ),
    },
    { id: "openPoints", body: items(c.open_points, n, chips, none("openPoints")) },
    { id: "nextSteps", body: items(c.next_steps, n, chips, none("nextSteps")) },
  ];

  return (
    <div className="space-y-6">
      <Actions
        meetingId={meetingId}
        title={title}
        content={c}
        names={names}
        canRegenerate={!readOnly}
      />
      {sections.map((s, i) => (
        <Block key={s.id} id={s.id} index={i} animate={animate}>
          {s.body}
        </Block>
      ))}
    </div>
  );
}

function Block({
  id,
  index,
  animate,
  children,
}: {
  id: Section;
  index: number;
  animate: boolean;
  children: ReactNode;
}) {
  const { t } = useTranslation();
  const section = (
    <section aria-labelledby={`sum-${id}`} className="space-y-3">
      <h2 id={`sum-${id}`} className="font-display text-lg font-semibold">
        {t(`summary.section.${id}`)}
      </h2>
      {children}
    </section>
  );
  return animate ? <Reveal index={index}>{section}</Reveal> : section;
}

function items(
  list: readonly { text: string; refs: string[] }[],
  n: (s: string) => string,
  chips: (refs: readonly string[]) => ReactNode,
  emptyText: string,
) {
  if (!list.length) return <Empty text={emptyText} />;
  return (
    <List>
      {list.map((x) => (
        <Entry key={`${x.text}|${x.refs.join()}`} refs={chips(x.refs)}>
          <p>{n(x.text)}</p>
        </Entry>
      ))}
    </List>
  );
}

const List = ({ children }: { children: ReactNode }) => <ul className="space-y-3">{children}</ul>;

const Empty = ({ text }: { text: string }) => <p className="text-muted italic">{text}</p>;

function Entry({ children, refs }: { children: ReactNode; refs: ReactNode }) {
  return (
    <li className="space-y-2 rounded-card border border-border bg-surface p-4 shadow-card">
      {children}
      {refs}
    </li>
  );
}

function Chips({
  refs,
  starts,
  onJump,
}: {
  refs: readonly string[];
  starts: ReadonlyMap<number, number>;
  onJump: (segmentIdx: number) => void;
}) {
  const { t } = useTranslation();
  const known = refs.flatMap((r) => {
    const idx = parseRef(r);
    const start = idx == null ? undefined : starts.get(idx);
    return idx == null || start == null ? [] : [{ idx, time: formatDuration(start) }];
  });
  if (!known.length) return null;
  return (
    <div className="flex flex-wrap gap-x-2 gap-y-3 pt-1">
      {known.map(({ idx, time }) => (
        <button
          key={idx}
          type="button"
          aria-label={t("summary.jump", { time })}
          onClick={() => onJump(idx)}
          // The ::before widens the touch target to 44 px without making the chip look heavy.
          className="relative inline-flex h-7 items-center gap-1 rounded-full bg-primary/15 px-2.5 text-xs font-semibold text-primary-text tabular-nums transition-colors before:absolute before:inset-x-0 before:-inset-y-2 before:content-[''] hover:bg-primary/25 focus-visible:outline-2"
        >
          <TextQuote className="size-3" aria-hidden />
          {time}
        </button>
      ))}
    </div>
  );
}

const pdfUrl = (id: string) => `/api/meetings/${encodeURIComponent(id)}/summary.pdf`;

function canShareFiles(): boolean {
  try {
    return (
      typeof navigator.canShare === "function" &&
      navigator.canShare({ files: [new File([], "x.pdf", { type: "application/pdf" })] })
    );
  } catch {
    return false;
  }
}

function Actions({
  meetingId,
  title,
  content,
  names,
  canRegenerate,
}: {
  meetingId: string;
  title: string;
  content: SummaryContent;
  names: SpeakerNames;
  canRegenerate: boolean;
}) {
  const { t } = useTranslation();
  const toast = useToast();
  const config = useConfig();
  const mail = useSendMail(meetingId);
  const regenerate = useRegenerate(meetingId);
  const [confirming, setConfirming] = useState(false);
  const [sharing, setSharing] = useState(false);
  const fail = (err: unknown) =>
    toast(err instanceof ApiError ? err.userMessage : t("errors.unknown"), "danger");

  const copy = async () => {
    const text = protocolText(title, content, names, {
      summary: t("summary.section.summary"),
      topics: t("summary.section.topics"),
      decisions: t("summary.section.decisions"),
      tasks: t("summary.section.tasks"),
      openPoints: t("summary.section.openPoints"),
      nextSteps: t("summary.section.nextSteps"),
      owner: t("summary.owner"),
      due: t("summary.due"),
      none: (s) => t(`summary.empty.${s}`),
    });
    try {
      await navigator.clipboard.writeText(text);
      toast(t("summary.copied"), "success");
    } catch {
      toast(t("summary.copyFailed"), "danger");
    }
  };

  const share = async () => {
    setSharing(true);
    try {
      const res = await fetch(pdfUrl(meetingId), { credentials: "same-origin" });
      if (!res.ok) throw new Error(String(res.status));
      const file = new File([await res.blob()], `${title}.pdf`, { type: "application/pdf" });
      await navigator.share({ files: [file], title });
    } catch (err) {
      // Closing the share sheet is not an error.
      if (!(err instanceof DOMException && err.name === "AbortError")) {
        toast(t("summary.pdfFailed"), "danger");
      }
    } finally {
      setSharing(false);
    }
  };

  const send = () =>
    mail.mutate(undefined, {
      onSuccess: () => toast(t("summary.mailSent"), "success"),
      onError: fail,
    });

  return (
    <div className="flex flex-wrap gap-2">
      {canShareFiles() ? (
        <Button variant="ghost" onClick={share} loading={sharing}>
          <FileText className="size-4" aria-hidden />
          {t("summary.pdfShare")}
        </Button>
      ) : (
        <a
          href={pdfUrl(meetingId)}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex min-h-11 items-center justify-center gap-2 rounded-control border border-border bg-surface-2/60 px-5 text-sm font-semibold hover:bg-surface-2"
        >
          <FileText className="size-4" aria-hidden />
          {t("summary.pdfOpen")}
        </a>
      )}
      {config.data?.mail_enabled && (
        <Button variant="ghost" onClick={send} loading={mail.isPending}>
          <Mail className="size-4" aria-hidden />
          {t("summary.mail")}
        </Button>
      )}
      <Button variant="ghost" onClick={copy}>
        <Copy className="size-4" aria-hidden />
        {t("summary.copy")}
      </Button>
      {canRegenerate && (
        <Button variant="ghost" onClick={() => setConfirming(true)}>
          <RefreshCw className="size-4" aria-hidden />
          {t("summary.regenerate")}
        </Button>
      )}
      <Dialog
        open={confirming}
        onClose={() => setConfirming(false)}
        title={t("summary.regenerateTitle")}
        description={t("summary.regenerateBody")}
      >
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="ghost" onClick={() => setConfirming(false)}>
            {t("summary.cancel")}
          </Button>
          <Button
            loading={regenerate.isPending}
            onClick={() =>
              regenerate.mutate(undefined, {
                onSuccess: () => setConfirming(false),
                onError: (err) => {
                  setConfirming(false);
                  fail(err);
                },
              })
            }
          >
            {t("summary.regenerateConfirm")}
          </Button>
        </div>
      </Dialog>
    </div>
  );
}
