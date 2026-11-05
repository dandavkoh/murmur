import { useQuery } from "@tanstack/react-query";
import { useSyncExternalStore } from "react";
import { api } from "../../lib/api";
import type { components } from "../../lib/api-types";
import {
  type FileUploadController,
  fileUploadController,
  type UploadSnapshot,
} from "./file-upload";

type Config = components["schemas"]["ConfigOut"];

export function useFileUpload(): { state: UploadSnapshot; controller: FileUploadController } {
  const state = useSyncExternalStore(
    fileUploadController.subscribe,
    fileUploadController.getSnapshot,
  );
  return { state, controller: fileUploadController };
}

/** Public server settings; the size limit is checked before a byte is sent. */
export function useConfig() {
  return useQuery({
    queryKey: ["config"],
    queryFn: () => api<Config>("/config"),
    staleTime: Number.POSITIVE_INFINITY,
  });
}
