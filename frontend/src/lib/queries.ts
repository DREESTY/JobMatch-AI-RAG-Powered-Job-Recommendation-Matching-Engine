import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { api, errorMessage } from "./api";
import type { GenerateResult, JobFacets, Profile, User, UserSettings } from "./types";

export const useMe = () =>
  useQuery({ queryKey: ["me"], queryFn: () => api<User>("/auth/me"), staleTime: 5 * 60_000 });

export const useProfile = () =>
  useQuery({ queryKey: ["profile"], queryFn: () => api<Profile>("/resume/profile") });

export const useSettings = () =>
  useQuery({ queryKey: ["settings"], queryFn: () => api<UserSettings>("/account/settings") });

export const useFacets = () =>
  useQuery({ queryKey: ["facets"], queryFn: () => api<JobFacets>("/jobs/facets") });

/** Everything that is derived from the profile, the weights or the job catalogue. */
export function useInvalidateMatches() {
  const client = useQueryClient();
  return () =>
    Promise.all(
      ["dashboard", "recommendations", "skill-gaps", "analysis", "jobs", "facets"].map((key) =>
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
