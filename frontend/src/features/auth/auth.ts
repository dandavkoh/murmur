import { queryOptions, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../lib/api";
import type { components } from "../../lib/api-types";

export type User = components["schemas"]["UserOut"];

export const ME_KEY = ["me"] as const;

/** Accepts "MANNER\alice" (and stray spaces); the backend wants the bare account name. */
export function normalizeUsername(input: string): string {
  const trimmed = input.trim();
  return trimmed.slice(trimmed.lastIndexOf("\\") + 1).trim();
}

export const meQuery = queryOptions({
  queryKey: ME_KEY,
  queryFn: () => api<User>("/auth/me"),
  staleTime: 5 * 60_000,
  // Offline must answer at once (RequireAuth then opens the app for local recording), not pause or retry.
  networkMode: "always",
  retry: false,
});

/** The signed-in user; a 401 error means "not signed in". */
export const useMe = () => useQuery(meQuery);

export function useLogin() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { username: string; password: string }) =>
      api<User>("/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: normalizeUsername(v.username), password: v.password }),
      }),
    onSuccess: (user) => qc.setQueryData(ME_KEY, user),
  });
}

export function useLogout() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api<void>("/auth/logout", { method: "POST" }),
    // Drop every cached query: nothing of the previous user may survive.
    onSettled: () => qc.clear(),
  });
}
