"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { FileText, Sparkles, Trash2, TriangleAlert } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { FileDrop } from "@/components/file-drop";
import { PageHeader } from "@/components/page-header";
import { ProfileForm } from "@/components/profile-form";
import { ErrorState, Skeleton } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { api, errorMessage } from "@/lib/api";
import { dateLabel } from "@/lib/format";
import { useGenerate, useInvalidateMatches, useProfile } from "@/lib/queries";
import type { Profile, ResumeUpload } from "@/lib/types";

const MAX_BYTES = 5 * 1024 * 1024;

export default function ProfilePage() {
  const profile = useProfile();
  const router = useRouter();
  const generate = useGenerate();
  return (
    <>
      <title>Resume and profile · JobMatch AI</title>
      <PageHeader
        title="Resume & profile"
        description="Matching uses exactly what is on this page, so correct anything that was read wrongly."
        action={
          profile.data?.is_matchable && (
            <Button loading={generate.isPending} onClick={() => generate.mutate(undefined, { onSuccess: () => router.push("/recommendations") })}>
              {!generate.isPending && <Sparkles aria-hidden />} {generate.isPending ? "Matching jobs…" : "Find my matches"}
            </Button>
          )
        }
      />
      {profile.isPending ? (
        <Skeleton className="h-96" />
      ) : profile.isError ? (
        <ErrorState error={profile.error} onRetry={() => profile.refetch()} />
      ) : (
        <div className="space-y-5">
          <ResumeCard profile={profile.data} />
          {/* A new version of the profile resets the form to the stored values. */}
          <ProfileForm key={profile.data.updated_at} profile={profile.data} />
        </div>
      )}
    </>
  );
}

function ResumeCard({ profile }: { profile: Profile }) {
  const queryClient = useQueryClient();
  const invalidate = useInvalidateMatches();
  const [warnings, setWarnings] = useState<string[]>([]);

  const upload = useMutation({
    mutationFn: (file: File) => {
      const form = new FormData();
      form.set("file", file);
      return api<ResumeUpload>("/resume/upload", { method: "POST", form });
    },
    onSuccess: async (result) => {
      queryClient.setQueryData(["profile"], result.profile);
      setWarnings(result.warnings);
      toast.success(`Resume read: ${result.profile.skills.length} skills found. Please check the details below.`);
      await invalidate();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });
  const remove = useMutation({
    mutationFn: () => api<Profile>("/resume/file", { method: "DELETE" }),
    onSuccess: (updated) => {
      queryClient.setQueryData(["profile"], updated);
      toast.success("Resume file deleted. Your profile is unchanged.");
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const onFile = (file: File) => {
    if (!/\.(pdf|docx)$/i.test(file.name)) toast.error("Choose a PDF or DOCX file.");
    else if (file.size > MAX_BYTES) toast.error("The file is larger than 5 MB.");
    else upload.mutate(file);
  };

  return (
    <Card>
      <CardHeader title="Resume" description={profile.resume_filename ? "A new upload replaces the extracted details. Your job preferences are kept." : undefined} />
      {profile.resume_filename && (
        <div className="mb-4 flex items-center gap-3 rounded-xl border px-4 py-3">
          <FileText className="size-5 shrink-0 text-primary" aria-hidden />
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-bold">{profile.resume_filename}</p>
            {profile.resume_uploaded_at && <p className="text-[13px] text-muted-foreground">Uploaded {dateLabel(profile.resume_uploaded_at)}</p>}
          </div>
          <ConfirmDialog
            title="Delete the resume file?"
            description="The stored file and its text are deleted. The profile details below stay."
            confirmLabel="Delete file"
            onConfirm={() => remove.mutate()}
            trigger={
              <Button variant="ghost" size="icon" aria-label="Delete resume file" loading={remove.isPending}>
                {!remove.isPending && <Trash2 aria-hidden />}
              </Button>
            }
          />
        </div>
      )}
      <FileDrop label={profile.resume_filename ? "Upload a new version" : "Choose your resume or drop it here"} hint="PDF or DOCX, up to 5 MB" accept=".pdf,.docx" busy={upload.isPending} busyLabel="Reading your resume…" onFile={onFile} />
      {warnings.length > 0 && (
        <ul role="status" className="mt-4 space-y-1.5 rounded-xl bg-warning-soft px-4 py-3 text-sm font-medium text-warning">
          {warnings.map((warning) => (
            <li key={warning} className="flex gap-2">
              <TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden /> {warning}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
