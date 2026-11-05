import { ApiError, api, NetworkError } from "../../lib/api";
import type { components } from "../../lib/api-types";
import { byUploadOrder, type ChunkStore } from "../recorder/chunk-store";
import { tryHold } from "../recorder/lock";
import { postFinish } from "../recorder/recorder-controller";
import { StalledError, Uploader, type UploadStatus } from "../recorder/uploader";
import { getUploadRecords, type UploadRecord, type UploadRecordStore } from "./upload-store";

/**
 * File upload (architecture.md §4): the same chunk protocol and the same `Uploader` as recording,
 * fed with 5 MB slices of the file instead of MediaRecorder chunks. Pure TypeScript, no React.
 *
 * The slices are read from the `File` on demand (`Blob.slice` does not load them into memory), so
 * nothing is copied into IndexedDB. Where to continue is always the server's `next_seq`.
 * ponytail: one upload at a time per tab; a queue of several files is a loop around `start`.
 */

export const SLICE_BYTES = 5 * 1024 * 1024;
const MB = 1024 * 1024;
const FINISH_PART = 0;

type Meeting = components["schemas"]["MeetingOut"];
type Part = components["schemas"]["PartOut"];

// -- file checks --

/** The server derives the stored extension from the MIME type; some browsers leave `type` empty. */
const EXT_MIME: Record<string, string> = {
  wav: "audio/wav",
  mp3: "audio/mpeg",
  m4a: "audio/mp4",
  aac: "audio/aac",
  ogg: "audio/ogg",
  oga: "audio/ogg",
  opus: "audio/ogg",
  flac: "audio/flac",
  webm: "audio/webm",
  mp4: "video/mp4",
};

/** File-picker filter: the extensions above plus whatever the OS calls audio. */
export const ACCEPT = `audio/*,video/mp4,video/webm,${Object.keys(EXT_MIME)
  .map((e) => `.${e}`)
  .join(",")}`;

const extensionOf = (name: string) => name.slice(name.lastIndexOf(".") + 1).toLowerCase();

/** MIME type to announce to the server, or null if this is not an audio/video file. */
export function mimeOf(file: Pick<File, "name" | "type">): string | null {
  if (/^(audio|video)\/[\w.+-]+$/.test(file.type)) return file.type;
  return file.name.includes(".") ? (EXT_MIME[extensionOf(file.name)] ?? null) : null;
}

export type FileProblem = "empty" | "type" | "size";

export function validateFile(file: File, maxUploadMb: number | undefined): FileProblem | null {
  if (file.size === 0) return "empty";
  if (!mimeOf(file)) return "type";
  if (maxUploadMb !== undefined && file.size > maxUploadMb * MB) return "size";
  return null;
}

/** "Weekly sync.final.wav" → "Weekly sync.final" */
export const titleFromName = (name: string): string => name.replace(/\.[^./\\]+$/, "").trim();

export const sameFile = (rec: UploadRecord, file: File): boolean =>
  rec.name === file.name && rec.size === file.size && rec.lastModified === file.lastModified;

export const sliceCount = (size: number, slice: number): number => Math.ceil(size / slice);

/** A `ChunkStore` over the file: part 0, one chunk per slice, from `startSeq` on. Nothing is written. */
export function sliceStore(
  file: Blob,
  meetingId: string,
  slice: number,
  startSeq: number,
): ChunkStore {
  const total = sliceCount(file.size, slice);
  return {
    putChunk: () => Promise.reject(new Error("file slices are read-only")),
    getChunk: async (k) =>
      k.meetingId === meetingId && k.part === FINISH_PART && k.seq < total
        ? file.slice(k.seq * slice, (k.seq + 1) * slice)
        : undefined,
    deleteChunk: async () => {}, // the file stays where it is
    listChunks: async (id) =>
      id === meetingId
        ? Array.from({ length: Math.max(0, total - startSeq) }, (_, i) => ({
            meetingId,
            part: FINISH_PART,
            seq: startSeq + i,
          })).sort(byUploadOrder)
        : [],
  };
}

// -- controller --

export type UploadPhase = "idle" | "starting" | "uploading" | "paused" | "finishing" | "done";
/** Keys of `upload.errors.*`. */
export type UploadError = "network" | "gone" | "wrongFile" | "otherTab" | "finish";

export interface UploadSnapshot {
  phase: UploadPhase;
  /** The upload in progress (or paused); null when idle. */
  current: UploadRecord | null;
  /** Slices the server has, 0..1. */
  progress: number;
  status: UploadStatus | null;
  error: UploadError | null;
  /** Meeting to open once everything is processed (`phase: "done"`). */
  doneId: string | null;
  /** Unfinished uploads of an earlier page load: pick the same file to continue. */
  pending: readonly UploadRecord[];
}

const IDLE: UploadSnapshot = {
  phase: "idle",
  current: null,
  progress: 0,
  status: null,
  error: null,
  doneId: null,
  pending: [],
};

const lockName = (meetingId: string) => `murmur-upload-${meetingId}`;

export class FileUploadController {
  private snap: UploadSnapshot = IDLE;
  private readonly listeners = new Set<() => void>();
  private file: File | null = null;
  private uploader: Uploader | null = null;
  private release: (() => void) | null = null;
  /** Bumped by every run and every pause: a run that is no longer current must not touch state. */
  private runId = 0;

  constructor(
    private readonly records: UploadRecordStore = getUploadRecords(),
    private readonly sliceBytes: number = SLICE_BYTES,
  ) {}

  subscribe = (fn: () => void): (() => void) => {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  };
  getSnapshot = (): UploadSnapshot => this.snap;

  private update(patch: Partial<UploadSnapshot>): void {
    this.snap = { ...this.snap, ...patch };
    for (const fn of this.listeners) fn();
  }

  /** Loads unfinished uploads of earlier page loads. */
  async init(): Promise<void> {
    const pending = await this.records.list().catch(() => [] as UploadRecord[]);
    this.update({
      pending: this.snap.current ? this.without(pending, this.snap.current) : pending,
    });
  }

  private without(list: readonly UploadRecord[], rec: UploadRecord): UploadRecord[] {
    return list.filter((r) => r.meetingId !== rec.meetingId);
  }

  /** Creates the meeting and uploads `file`. The caller has run `validateFile`. */
  async start(file: File, title: string): Promise<void> {
    if (this.snap.phase !== "idle") return;
    const mime = mimeOf(file);
    if (!mime) return;
    this.update({ phase: "starting", error: null });
    let meeting: Meeting;
    try {
      meeting = await api<Meeting>("/meetings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          source: "upload",
          mime,
          ...(title.trim() && { title: title.trim() }),
        }),
      });
    } catch (e) {
      return this.update({
        phase: "idle",
        error: e instanceof NetworkError ? "network" : "finish",
      });
    }
    const rec: UploadRecord = {
      meetingId: meeting.id,
      title: meeting.title,
      name: file.name,
      size: file.size,
      lastModified: file.lastModified,
      mime,
      slice: this.sliceBytes,
    };
    // Written before the first byte goes out: a reload from now on can find this upload.
    await this.records.put(rec).catch(() => {}); // private mode: the upload works, only resuming does not
    await this.run(file, rec);
  }

  /** Continues an unfinished upload of an earlier page load with the file the user picked again. */
  async resumeWith(file: File, meetingId: string): Promise<void> {
    if (this.snap.phase !== "idle") return;
    const rec = this.snap.pending.find((r) => r.meetingId === meetingId);
    if (!rec) return;
    if (!sameFile(rec, file)) return this.update({ error: "wrongFile" });
    this.update({ pending: this.without(this.snap.pending, rec) });
    await this.run(file, rec);
  }

  /** Stops sending; what the server has stays. `resume` (or a reload and `resumeWith`) goes on. */
  pause(): void {
    if (this.snap.phase !== "uploading") return;
    this.runId++;
    this.uploader?.close();
    this.uploader = null;
    this.update({ phase: "paused" });
  }

  /** Goes on from what the server has. Also the retry after a stall or a failed finish. */
  async resume(): Promise<void> {
    const { current } = this.snap;
    if (this.snap.phase !== "paused" || !current || !this.file) return;
    await this.run(this.file, current);
  }

  /** Deletes the unfinished meeting and the local record. */
  async discard(meetingId: string): Promise<void> {
    if (this.snap.current?.meetingId === meetingId) {
      this.runId++;
      this.uploader?.close();
      this.uploader = null;
      this.file = null;
      this.release?.();
      this.release = null;
      this.update({ ...IDLE, pending: this.snap.pending });
    } else {
      this.update({ pending: this.snap.pending.filter((r) => r.meetingId !== meetingId) });
    }
    await api(`/meetings/${meetingId}`, { method: "DELETE" }).catch(() => {}); // 404: already gone
    await this.records.delete(meetingId).catch(() => {});
  }

  dismissError(): void {
    this.update({ error: null });
  }

  /** After the page has navigated to the finished meeting. */
  reset(): void {
    if (this.snap.phase === "done") this.update({ ...IDLE, pending: this.snap.pending });
  }

  // -- internals --

  private async run(file: File, rec: UploadRecord): Promise<void> {
    const id = ++this.runId;
    const current = () => id === this.runId;
    this.file = file;
    this.update({ phase: "uploading", current: rec, error: null, status: null });
    this.release ??= await tryHold(lockName(rec.meetingId));
    if (!this.release) return this.fail("otherTab", rec, current);
    const total = sliceCount(rec.size, rec.slice);
    try {
      // The server is the truth about what it has: after a pause, a reload or a lost response.
      const part = await api<Part>(`/meetings/${rec.meetingId}/parts/${FINISH_PART}`);
      const startSeq = Math.min(part.next_seq, total);
      const uploader = await Uploader.create(rec.meetingId, {
        store: sliceStore(file, rec.meetingId, rec.slice, startSeq),
      });
      if (!current()) return uploader.close();
      this.uploader = uploader;
      const publish = (status: UploadStatus) =>
        current() && this.update({ status, progress: (total - status.pending) / total });
      uploader.subscribe(publish);
      publish(uploader.getStatus());
      await uploader.idle();
      if (!current()) return;
      this.update({ phase: "finishing", progress: 1 });
      await postFinish(rec.meetingId);
    } catch (e) {
      if (!current()) return; // paused or discarded: not an error
      if (e instanceof StalledError) return this.update({ phase: "paused" }); // reason is in `status`
      if (e instanceof ApiError && (e.status === 404 || e.status === 409)) {
        await this.records.delete(rec.meetingId).catch(() => {});
        this.file = null;
        this.release?.();
        this.release = null;
        return this.update({ ...IDLE, pending: this.snap.pending, error: "gone" });
      }
      return this.fail(e instanceof NetworkError ? "network" : "finish", rec, current);
    }
    await this.records.delete(rec.meetingId).catch(() => {});
    this.uploader?.close();
    this.uploader = null;
    this.file = null;
    this.release?.();
    this.release = null;
    this.update({ phase: "done", doneId: rec.meetingId });
  }

  /** Everything stays: the file is still in memory and the server keeps what it has. */
  private fail(error: UploadError, rec: UploadRecord, current: () => boolean): void {
    if (!current()) return;
    this.uploader?.close();
    this.uploader = null;
    this.update({ phase: "paused", current: rec, error });
  }
}

export const fileUploadController = new FileUploadController();
