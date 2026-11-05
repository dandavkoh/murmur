import { ApiError, api, NetworkError } from "../../lib/api";
import type { components } from "../../lib/api-types";
import { getRecorderStore, type SessionRecord, type SessionStore } from "./chunk-store";
import { tryHold } from "./lock";
import {
  createLevelMeter,
  keepAwake,
  type LevelMeter,
  openMic,
  pickMime,
  stopStream,
} from "./media";
import { backoffMs, StalledError, Uploader, type UploadStatus } from "./uploader";

type Meeting = components["schemas"]["MeetingOut"];
type Part = components["schemas"]["PartOut"];

const STORE_ATTEMPTS = 3;
const STORE_RETRY_MS = 500;
const FINISH_TIMEOUT_MS = 30_000;
const PROMOTE_RETRY_MAX_MS = 5_000;

/**
 * A recording started without a connection runs under a local id; chunks are kept as usual and
 * the meeting is created on the server as soon as the network is back (`promote`).
 */
const LOCAL_PREFIX = "local-";
export const isLocalId = (id: string): boolean => id.startsWith(LOCAL_PREFIX);

const createMeeting = (mime: string, title: string) =>
  api<Meeting>("/meetings", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ source: "live", mime, ...(title.trim() && { title: title.trim() }) }),
    signal: AbortSignal.timeout(FINISH_TIMEOUT_MS),
  });

/** MediaRecorder timeslice: at most this much audio is lost if the page dies. */
export const CHUNK_MS = 3_000;

export type Phase = "idle" | "starting" | "recording" | "paused" | "interrupted" | "finishing";
/** Keys of `recorder.errors.*`. */
export type RecorderError =
  | "permission"
  | "noDevice"
  | "unsupported"
  | "network"
  | "storage"
  | "finish";

export interface RecorderSnapshot {
  phase: Phase;
  meetingId: string | null;
  title: string;
  /** elapsed = baseMs + (runningSince ? performance.now() - runningSince : 0) */
  baseMs: number;
  runningSince: number | null;
  analyser: AnalyserNode | null;
  /** The system muted the microphone (iOS lock screen, incoming call). */
  micMuted: boolean;
  error: RecorderError | null;
  uploads: Readonly<Record<string, UploadStatus>>;
  /** Recordings of an earlier page load that wait for a decision (continue or finish). */
  orphans: readonly SessionRecord[];
}

const IDLE: RecorderSnapshot = {
  phase: "idle",
  meetingId: null,
  title: "",
  baseMs: 0,
  runningSince: null,
  analyser: null,
  micMuted: false,
  error: null,
  uploads: {},
  orphans: [],
};

interface ActiveMedia {
  stream: MediaStream;
  rec: MediaRecorder;
  meter: LevelMeter | null;
  releaseWake: () => void;
  stopRequested: boolean;
  stopped: Promise<void>;
  markStopped: () => void;
}

export const elapsedMs = (s: Pick<RecorderSnapshot, "baseMs" | "runningSince">): number =>
  s.baseMs + (s.runningSince === null ? 0 : performance.now() - s.runningSince);

class RecorderFailure extends Error {
  constructor(readonly code: RecorderError) {
    super(code);
  }
}

const micErrorCode = (e: unknown): RecorderError =>
  e instanceof DOMException && e.name === "NotFoundError" ? "noDevice" : "permission";

export class RecorderController {
  private snap: RecorderSnapshot = IDLE;
  private readonly listeners = new Set<() => void>();
  private readonly uploaders = new Map<string, Uploader>();
  /** Chunk writes run strictly one after another, so a seq is only used once its chunk is stored. */
  private writeChain: Promise<void> = Promise.resolve();
  private storageFailed = false;
  private session: SessionRecord | null = null;
  private media: ActiveMedia | null = null;
  private seq = 0;
  private titleSynced = "";
  private initDone: Promise<void> | null = null;
  private listening = false;
  /** Recordings this tab owns (Web Locks); another tab's recordings are none of our business. */
  private readonly held = new Map<string, () => void>();
  private readonly promotions = new Map<string, Promise<string>>();

  constructor(private readonly store: SessionStore = getRecorderStore()) {}

  subscribe = (fn: () => void): (() => void) => {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  };
  getSnapshot = (): RecorderSnapshot => this.snap;

  private update(patch: Partial<RecorderSnapshot>): void {
    this.snap = { ...this.snap, ...patch };
    for (const fn of this.listeners) fn();
  }

  // -- lifecycle --

  /** Finds recordings an earlier page load left behind and starts uploading their chunks. */
  init(): Promise<void> {
    if (!this.listening) {
      this.listening = true;
      document.addEventListener("visibilitychange", this.checkAlive);
    }
    this.initDone ??= this.findOrphans();
    for (const u of this.uploaders.values()) if (u.getStatus().stall === "auth") u.retry();
    return this.initDone;
  }

  private async findOrphans(): Promise<void> {
    let sessions: SessionRecord[];
    try {
      sessions = await this.store.listSessions();
      // Finish moves a crash interrupted before anything else looks at these recordings.
      const interrupted = sessions.filter((s) => s.promotedTo && isLocalId(s.meetingId));
      for (const s of interrupted) {
        if (await this.claim(s.meetingId)) await this.promote(s.meetingId, s).catch(() => {});
      }
      if (interrupted.length > 0) sessions = await this.store.listSessions();
      const known = new Set(sessions.map((s) => s.meetingId));
      for (const id of await this.store.listChunkedMeetings()) {
        if (!known.has(id)) sessions.push(await this.recover(id));
      }
    } catch {
      this.initDone = null; // try again on the next mount
      return; // IndexedDB unavailable (e.g. private mode): start() reports it
    }
    const mine: SessionRecord[] = [];
    for (const s of sessions) if (await this.claim(s.meetingId)) mine.push(s);
    await Promise.all(
      mine.map((s) =>
        isLocalId(s.meetingId)
          ? this.promote(s.meetingId, s).catch(() => {}) // retried by finalize()
          : this.uploaderFor(s.meetingId),
      ),
    );
    this.update({ orphans: mine.filter((s) => s.meetingId !== this.snap.meetingId) });
  }

  /** Chunks without a session record (crash between the two writes): rebuild what we can. */
  private async recover(meetingId: string): Promise<SessionRecord> {
    const chunks = await this.store.listChunks(meetingId);
    const local = isLocalId(meetingId);
    const meeting = local ? null : await api<Meeting>(`/meetings/${meetingId}`).catch(() => null);
    const part0 = local
      ? null
      : await api<Part>(`/meetings/${meetingId}/parts/0`).catch(() => null);
    const rec: SessionRecord = {
      meetingId,
      title: meeting?.title ?? "",
      mime: part0?.mime ?? pickMime() ?? "audio/webm",
      part: Math.max(0, ...chunks.map((k) => k.part)),
      chunks: chunks.length,
      elapsedMs: 0,
      phase: "stopped", // the user can only finish it: the true state is unknown
    };
    await this.store.putSession(rec).catch(() => {});
    return rec;
  }

  private async claim(meetingId: string): Promise<boolean> {
    if (this.held.has(meetingId)) return true;
    const release = await tryHold(`murmur-recording-${meetingId}`);
    if (release) this.held.set(meetingId, release);
    return release !== null;
  }

  private release(meetingId: string): void {
    this.held.get(meetingId)?.();
    this.held.delete(meetingId);
  }

  /** Local (not yet created) meetings have no uploader: their chunks wait in the store. */
  private async uploaderFor(meetingId: string): Promise<Uploader | null> {
    if (isLocalId(meetingId)) return null;
    const known = this.uploaders.get(meetingId);
    if (known) return known;
    const u = await Uploader.create(meetingId, { store: this.store });
    this.uploaders.set(meetingId, u);
    const publish = (s: UploadStatus) =>
      this.update({ uploads: { ...this.snap.uploads, [meetingId]: s } });
    u.subscribe(publish);
    publish(u.getStatus());
    return u;
  }

  /** After returning from the background: a dead track means the OS cut the microphone. */
  private checkAlive = (): void => {
    const m = this.media;
    if (document.visibilityState !== "visible" || !m || m.stopRequested) return;
    const ended = m.stream.getAudioTracks().every((t) => t.readyState === "ended");
    if (ended && m.rec.state !== "inactive") m.rec.stop();
  };

  // -- recording --

  async start(title: string): Promise<void> {
    if (this.snap.phase !== "idle") return;
    this.update({ phase: "starting", error: null, title });
    let stream: MediaStream | null = null;
    try {
      try {
        stream = await openMic();
      } catch (e) {
        throw new RecorderFailure(micErrorCode(e));
      }
      const mime = pickMime();
      if (!mime) throw new RecorderFailure("unsupported");
      // No connection: record anyway under a local id, the meeting is created later.
      const meeting = await createMeeting(mime, title).catch((e) => {
        if (e instanceof NetworkError) return null;
        throw new RecorderFailure("network");
      });
      const id = meeting?.id ?? `${LOCAL_PREFIX}${crypto.randomUUID()}`;
      const session: SessionRecord = {
        meetingId: id,
        title: meeting?.title ?? title.trim(),
        mime,
        part: 0,
        chunks: 0,
        elapsedMs: 0,
        phase: "recording",
      };
      // Persist before the first byte is recorded: a reload from now on can find this recording.
      await this.store.putSession(session).catch(() => {
        throw new RecorderFailure("storage");
      });
      void navigator.storage?.persist?.();
      this.session = session;
      await this.claim(id);
      this.titleSynced = meeting?.title ?? "";
      this.update({ title: meeting?.title ?? title, meetingId: id });
      if (meeting) await this.uploaderFor(id);
      else void this.promote(id, session).catch(() => {}); // retried by finalize()
      this.beginPart(stream, 0, 0);
    } catch (e) {
      if (stream) stopStream(stream);
      this.session = null;
      this.update({
        ...IDLE,
        uploads: this.snap.uploads,
        orphans: this.snap.orphans,
        error: this.toError(e),
      });
    }
  }

  /** Records a new part into an existing meeting: after an interruption or from the resume dialog. */
  async continueRecording(meetingId: string): Promise<void> {
    const orphan = this.snap.orphans.find((o) => o.meetingId === meetingId);
    const session = orphan ?? (this.snap.phase === "interrupted" ? this.session : null);
    if (!session || session.meetingId !== meetingId) return;
    if (this.snap.phase !== "idle" && this.snap.phase !== "interrupted") return;
    if (typeof MediaRecorder === "undefined" || !MediaRecorder.isTypeSupported(session.mime)) {
      return this.update({ error: "unsupported" });
    }
    let stream: MediaStream;
    try {
      stream = await openMic();
    } catch (e) {
      return this.update({ error: micErrorCode(e) });
    }
    try {
      const part = await this.nextPart(session);
      if (part === null) return stopStream(stream); // already finished elsewhere; forgotten
      this.session = { ...session, part, chunks: 0, phase: "recording" };
      await this.store.putSession(this.session);
      await this.uploaderFor(meetingId);
      this.titleSynced = session.title;
      this.update({
        meetingId,
        title: session.title,
        orphans: this.snap.orphans.filter((o) => o.meetingId !== meetingId),
        error: null,
      });
      this.beginPart(stream, part, 0);
    } catch {
      stopStream(stream);
      this.session = null;
      this.update({ error: "storage" });
    }
  }

  /**
   * Part index for the continued recording; null if the meeting was finished in the meantime.
   * Never reuses an index that holds audio, locally or on the server (the server answers 200
   * for known seqs and would silently discard the new audio). Works offline: the server checks
   * are an extra safety, not a requirement.
   */
  private async nextPart(session: SessionRecord): Promise<number | null> {
    const meeting = await api<Meeting>(`/meetings/${session.meetingId}`).catch(() => null);
    if (meeting && meeting.status !== "recording" && meeting.status !== "uploading") {
      await this.forget(session.meetingId);
      return null;
    }
    const stored = await this.store.listChunks(session.meetingId);
    const usedLocally = session.chunks > 0 || stored.some((k) => k.part === session.part);
    const usedOnServer = await api<Part>(`/meetings/${session.meetingId}/parts/${session.part}`)
      .then((p) => p.next_seq > 0)
      .catch(() => false);
    return usedLocally || usedOnServer ? session.part + 1 : session.part;
  }

  private beginPart(stream: MediaStream, part: number, firstSeq: number): void {
    const session = this.session;
    if (!session) return;
    const rec = new MediaRecorder(stream, { mimeType: session.mime });
    let markStopped = () => {};
    const stopped = new Promise<void>((resolve) => (markStopped = resolve));
    const meter = createLevelMeter(stream);
    const media: ActiveMedia = {
      stream,
      rec,
      meter,
      releaseWake: keepAwake(),
      stopRequested: false,
      stopped,
      markStopped,
    };
    this.media = media;
    this.seq = firstSeq;
    this.storageFailed = false;

    rec.ondataavailable = (e) => this.onChunk(part, e.data);
    rec.onstop = () => this.onRecorderStopped(media);
    rec.onerror = () => rec.state !== "inactive" && rec.stop();
    for (const track of stream.getAudioTracks()) {
      track.onended = () => rec.state !== "inactive" && rec.stop();
      track.onmute = () => this.update({ micMuted: true });
      track.onunmute = () => this.update({ micMuted: false });
    }
    rec.start(CHUNK_MS);
    this.update({
      phase: "recording",
      baseMs: session.elapsedMs,
      runningSince: performance.now(),
      analyser: meter?.analyser ?? null,
      micMuted: false,
    });
  }

  /** Stored first (IndexedDB), then uploaded; the record is updated only once the chunk is safe. */
  private onChunk(part: number, data: Blob): void {
    if (data.size === 0) return;
    this.writeChain = this.writeChain.then(() => this.storeChunk(part, data));
  }

  /**
   * Writes the chunk, retrying a few times from memory. If the device refuses (quota, eviction),
   * recording stops: carrying on would leave a hole in the part, and everything after a hole
   * would be stuck on the device. Chunks stored so far stay and can be finished; the user can
   * continue as a new part.
   */
  private async storeChunk(part: number, data: Blob): Promise<void> {
    const id = this.snap.meetingId;
    if (this.storageFailed || !id) return;
    for (let attempt = 1; attempt <= STORE_ATTEMPTS; attempt++) {
      try {
        const uploader = this.uploaders.get(id);
        if (uploader) await uploader.enqueue(part, this.seq, data);
        else await this.store.putChunk({ meetingId: id, part, seq: this.seq }, data); // local meeting
        this.seq++;
        if (this.session) {
          this.session = { ...this.session, chunks: this.seq, elapsedMs: elapsedMs(this.snap) };
          await this.store.putSession(this.session).catch(() => {}); // best effort: only the timer
        }
        return;
      } catch {
        if (attempt < STORE_ATTEMPTS) await new Promise((r) => setTimeout(r, STORE_RETRY_MS));
      }
    }
    this.storageFailed = true;
    this.update({ error: "storage" });
    if (this.media && this.media.rec.state !== "inactive") this.media.rec.stop(); // -> interrupted
  }

  private onRecorderStopped(media: ActiveMedia): void {
    stopStream(media.stream);
    media.meter?.close();
    media.releaseWake();
    if (this.media === media) this.media = null;
    if (!media.stopRequested) {
      // Not the user: the OS or a device change ended the microphone. Everything so far is safe.
      const elapsed = elapsedMs(this.snap);
      if (this.session) {
        this.session = { ...this.session, elapsedMs: elapsed };
        void this.store.putSession(this.session).catch(() => {}); // elapsed time only
      }
      this.update({ phase: "interrupted", baseMs: elapsed, runningSince: null, analyser: null });
    }
    media.markStopped();
  }

  pause(): void {
    if (this.snap.phase !== "recording" || !this.media) return;
    this.media.rec.pause();
    this.update({ phase: "paused", baseMs: elapsedMs(this.snap), runningSince: null });
  }

  resume(): void {
    if (this.snap.phase !== "paused" || !this.media) return;
    this.media.rec.resume();
    this.update({ phase: "recording", runningSince: performance.now() });
  }

  /** Stops, uploads what is left, tells the server to process. Resolves with the meeting id. */
  async stop(): Promise<string | null> {
    const meetingId = this.snap.meetingId;
    if (!meetingId || this.snap.phase === "finishing") return null;
    const elapsed = elapsedMs(this.snap);
    this.update({
      phase: "finishing",
      baseMs: elapsed,
      runningSince: null,
      analyser: null,
      error: null,
    });
    if (this.session) {
      this.session = { ...this.session, phase: "stopped", elapsedMs: elapsed };
      await this.store.putSession(this.session).catch(() => this.update({ error: "storage" }));
    }
    const media = this.media;
    if (media) {
      media.stopRequested = true;
      if (media.rec.state !== "inactive") media.rec.stop(); // fires the last dataavailable, then stop
      await media.stopped;
    }
    return this.finalize(meetingId);
  }

  setTitle(title: string): void {
    this.update({ title });
  }

  /** Best effort: a failed rename never blocks the recording; `finalize` tries once more. */
  async commitTitle(): Promise<void> {
    const { meetingId, title } = this.snap;
    const next = title.trim();
    if (!meetingId || isLocalId(meetingId) || !next || next === this.titleSynced) return;
    try {
      await api(`/meetings/${meetingId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title: next }),
      });
      this.titleSynced = next;
    } catch {
      /* retried at finish */
    }
  }

  // -- offline start --

  private async sessionOf(meetingId: string): Promise<SessionRecord> {
    const found =
      (this.session?.meetingId === meetingId ? this.session : null) ??
      this.snap.orphans.find((o) => o.meetingId === meetingId) ??
      (await this.store.listSessions()).find((s) => s.meetingId === meetingId);
    if (!found) throw new Error("session missing");
    return found;
  }

  /** Creates the meeting of a local recording (retrying until the network is back), then re-keys. */
  private promote(localId: string, session: SessionRecord): Promise<string> {
    const known = this.promotions.get(localId);
    if (known) return known;
    const run = async (): Promise<string> => {
      for (let attempt = 1; ; attempt++) {
        try {
          const title = this.snap.meetingId === localId ? this.snap.title : session.title;
          let meeting: Meeting | null = null;
          if (session.promotedTo) {
            // A move that was interrupted by a crash: the meeting exists already.
            try {
              meeting = await api<Meeting>(`/meetings/${session.promotedTo}`);
            } catch (e) {
              if (!(e instanceof ApiError) || e.status !== 404) throw e;
            }
          }
          meeting ??= await createMeeting(session.mime, title);
          // Serialised with the chunk writes: nothing is written under either id meanwhile.
          const done = this.writeChain.then(() => this.rekey(localId, meeting));
          this.writeChain = done.catch(() => {});
          await done;
          return meeting.id;
        } catch (e) {
          if (!(e instanceof NetworkError)) throw e;
          const wait = Math.min(backoffMs(attempt), PROMOTE_RETRY_MAX_MS);
          await new Promise((r) => setTimeout(r, wait));
        }
      }
    };
    const promotion = run();
    this.promotions.set(localId, promotion);
    promotion.catch(() => this.promotions.delete(localId)); // a failed promotion may be retried
    return promotion;
  }

  /** Moves chunks and session from the local id to the server's id, copy first, delete after. */
  private async rekey(localId: string, meeting: Meeting): Promise<void> {
    const { promotedTo: _marker, ...base } = await this.sessionOf(localId);
    // Marker first: from here on a crash resumes this move instead of creating another meeting.
    await this.store.putSession({ ...base, promotedTo: meeting.id });
    const chunks = await this.store.listChunks(localId);
    for (const key of chunks) {
      const data = await this.store.getChunk(key);
      if (data) await this.store.putChunk({ ...key, meetingId: meeting.id }, data);
    }
    const next: SessionRecord = {
      ...base,
      meetingId: meeting.id,
      title: base.title || meeting.title,
    };
    await this.store.putSession(next);
    await this.claim(meeting.id);
    for (const key of chunks) await this.store.deleteChunk(key);
    await this.store.deleteSession(localId).catch(() => {});
    this.release(localId);
    if (this.snap.meetingId === localId) {
      this.session = next;
      this.titleSynced = meeting.title;
      const typed = this.snap.title.trim();
      this.update({ meetingId: meeting.id, title: typed ? this.snap.title : meeting.title });
    } else {
      this.update({
        orphans: this.snap.orphans.map((o) => (o.meetingId === localId ? next : o)),
      });
    }
    await this.uploaderFor(meeting.id); // picks up the re-keyed chunks and starts uploading
  }

  // -- finishing --

  /**
   * Waits until every chunk is on the server (as long as it takes while offline), then calls
   * `finish`. Used for the active recording and for orphans. Returns null if it did not complete;
   * the data then stays on the device.
   */
  async finalize(localOrRealId: string): Promise<string | null> {
    let meetingId = localOrRealId;
    try {
      await this.writeChain; // the last chunk may still be on its way into IndexedDB
      if (isLocalId(meetingId))
        meetingId = await this.promote(meetingId, await this.sessionOf(meetingId));
      const uploader = await this.uploaderFor(meetingId);
      if (!uploader) throw new Error("no uploader");
      if (uploader.getStatus().stall) uploader.retry(); // "try again" after e.g. signing in anew
      await uploader.idle();
      if (meetingId === this.snap.meetingId) await this.commitTitle();
      await postFinish(meetingId);
    } catch (e) {
      if (e instanceof ApiError && e.code === "no_audio") {
        // Nothing was ever recorded (stopped within the first seconds): drop the empty meeting.
        await api(`/meetings/${meetingId}`, { method: "DELETE" }).catch(() => {});
        await this.forget(meetingId);
        return null;
      }
      if (!(e instanceof StalledError)) this.update({ error: "finish" }); // stalls show via `uploads`
      return null;
    }
    await this.forget(meetingId);
    return meetingId;
  }

  /** Removes the local session (chunks are gone by now, or explicitly discarded). */
  private async forget(meetingId: string): Promise<void> {
    // A failing delete must not keep the UI stuck; at worst the dialog offers the meeting again.
    await this.store.deleteSession(meetingId).catch(() => {});
    this.release(meetingId);
    this.uploaders.get(meetingId)?.close();
    this.uploaders.delete(meetingId);
    const { [meetingId]: _gone, ...uploads } = this.snap.uploads;
    const orphans = this.snap.orphans.filter((o) => o.meetingId !== meetingId);
    if (this.snap.meetingId === meetingId) {
      this.session = null;
      this.update({ ...IDLE, uploads, orphans });
    } else {
      this.update({ uploads, orphans });
    }
  }

  /** User-confirmed: throws away the unsent chunks of a recording the server will not take. */
  async discard(meetingId: string): Promise<void> {
    this.uploaders.get(meetingId)?.close();
    for (const key of await this.store.listChunks(meetingId)) await this.store.deleteChunk(key);
    // What the server already has should not sit in an open meeting forever: process it.
    await api(`/meetings/${meetingId}/finish`, { method: "POST" }).catch(() => {});
    await this.forget(meetingId);
  }

  dismissError(): void {
    this.update({ error: null });
  }

  private toError(e: unknown): RecorderError {
    return e instanceof RecorderFailure ? e.code : "network";
  }
}

/** `finish` is idempotent, so a lost response is simply retried until the server answers. */
export async function postFinish(meetingId: string): Promise<void> {
  for (let attempt = 1; ; attempt++) {
    try {
      await api(`/meetings/${meetingId}/finish`, {
        method: "POST",
        signal: AbortSignal.timeout(FINISH_TIMEOUT_MS), // a hung connection is retried like a dropped one
      });
      return;
    } catch (e) {
      if (!(e instanceof NetworkError)) throw e;
      await new Promise((r) => setTimeout(r, backoffMs(attempt)));
    }
  }
}

export const recorderController = new RecorderController();
