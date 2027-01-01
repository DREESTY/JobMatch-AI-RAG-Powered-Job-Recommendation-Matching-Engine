import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { api, ApiError, errorMessage } from "./api";
import type { CatalogueStatistics, GenerateResult, JobFacets, Profile, SignInOptions, SyncStatus, User, UserSettings } from "./types";

/** Null for visitors. That is a valid answer: as an error, every new component would ask again. */
async function currentUser(): Promise<User | null> {
  try {
    return await api<User>("/auth/me");
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return null;
    throw error;
  }
}

export const useMe = () => useQuery({ queryKey: ["me"], queryFn: currentUser, staleTime: 5 * 60_000 });

export const useProfile = () =>
  useQuery({ queryKey: ["profile"], queryFn: () => api<Profile>("/resume/profile") });

export const useSettings = () =>
  useQuery({ queryKey: ["settings"], queryFn: () => api<UserSettings>("/account/settings") });

export const useFacets = () => useQuery({ queryKey: ["facets"], queryFn: () => api<JobFacets>("/jobs/facets") });

export const useStatistics = () =>
  useQuery({ queryKey: ["statistics"], queryFn: () => api<CatalogueStatistics>("/jobs/statistics") });

export const useSyncStatus = () =>
  useQuery({ queryKey: ["sync-status"], queryFn: () => api<SyncStatus>("/jobs/sync/status") });

/** Everything that is derived from the profile, the weights or the job catalogue. */
/** What the server offers for signing in and recovering an account. Does not change while it runs. */
export function useSignInOptions() {
  return useQuery({ queryKey: ["sign-in-options"], queryFn: () => api<SignInOptions>("/auth/options"), staleTime: Infinity });
}

export function useInvalidateMatches() {
  const client = useQueryClient();
  return () =>
    Promise.all(
      ["dashboard", "recommendations", "skill-gaps", "analysis", "jobs", "facets", "statistics", "sync-status"].map((key) =>
        client.invalidateQueries({ queryKey: [key] }),
      ),
    );
}

export function useGenerate() {
  const invalidate = useInvalidateMatches();
  return useMutation({
    mutationFn: () => api<GenerateResult>("/recommendations/generate", { method: "POST" }),
    onSuccess: async (result) => {
      await invalidate();
      toast.success(
        result.generated
          ? `${result.generated} recommendations from ${result.jobs_considered} retrieved jobs`
          : "No job scored high enough to recommend",
      );
    },
    onError: (error) => toast.error(errorMessage(error)),
  });
}
