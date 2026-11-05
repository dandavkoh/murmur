import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../lib/api";
import type { components } from "../../lib/api-types";

type UserSettings = components["schemas"]["SettingsOut"];
export type ApiToken = components["schemas"]["TokenOut"];
export type CreatedToken = components["schemas"]["TokenCreated"];

const SETTINGS_KEY = ["me", "settings"] as const;
const TOKENS_KEY = ["me", "tokens"] as const;
const JSON_HEADERS = { "Content-Type": "application/json" };

export const useUserSettings = () =>
  useQuery({ queryKey: SETTINGS_KEY, queryFn: () => api<UserSettings>("/me/settings") });

export function usePatchSettings() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (patch: components["schemas"]["SettingsPatch"]) =>
      api<UserSettings>("/me/settings", {
        method: "PATCH",
        headers: JSON_HEADERS,
        body: JSON.stringify(patch),
      }),
    onSuccess: (data) => qc.setQueryData(SETTINGS_KEY, data),
  });
}

export const useTokens = () =>
  useQuery({ queryKey: TOKENS_KEY, queryFn: () => api<ApiToken[]>("/me/tokens") });

export function useCreateToken() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (name: string) =>
      api<CreatedToken>("/me/tokens", {
        method: "POST",
        headers: JSON_HEADERS,
        body: JSON.stringify({ name }),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: TOKENS_KEY }),
  });
}

export function useRevokeToken() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => api<void>(`/me/tokens/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: TOKENS_KEY }),
  });
}
