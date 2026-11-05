import { createStore, del, get, keys, set, type UseStore } from "idb-keyval";

/**
 * What survives a reload of a file upload. The file itself does not: a `File` cannot be kept
 * across page loads in every browser, so the user picks the same file again and it is checked
 * against name, size and modification time. The server's `next_seq` says where to continue.
 */
export interface UploadRecord {
  meetingId: string;
  title: string;
  name: string;
  size: number;
  lastModified: number;
  mime: string;
  /** Slice size in bytes the part was cut with: a resumed upload must cut it the same way. */
  slice: number;
}

export interface UploadRecordStore {
  put(rec: UploadRecord): Promise<void>;
  delete(meetingId: string): Promise<void>;
  list(): Promise<UploadRecord[]>;
}

/** Own database: `createStore` cannot add an object store to the recorder's existing one. */
export function createIdbRecordStore(
  store: UseStore = createStore("murmur-uploads", "uploads"),
): UploadRecordStore {
  return {
    put: (rec) => set(rec.meetingId, rec, store),
    delete: (id) => del(id, store),
    async list() {
      const recs = await Promise.all((await keys(store)).map((k) => get<UploadRecord>(k, store)));
      return recs.filter((r): r is UploadRecord => r !== undefined);
    },
  };
}

let shared: UploadRecordStore | undefined;
/** Lazy: opening IndexedDB at import time would break every test that merely imports this module. */
export const getUploadRecords = (): UploadRecordStore => {
  shared ??= createIdbRecordStore();
  return shared;
};
