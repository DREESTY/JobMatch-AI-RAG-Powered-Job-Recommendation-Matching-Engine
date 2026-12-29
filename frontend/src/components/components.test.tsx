import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import type { Explanation, MatchResult } from "@/lib/types";
import { employerJob, mockApi, profile, renderWithQuery } from "@/test/utils";

import { DebouncedInput } from "./filters";
import { RecommendationCard } from "./job-card";
import { ExplanationCard } from "./match/explanation-card";
import { RequirementsCard } from "./match/match-cards";
import { Pagination } from "./pagination";
import { ProfileForm } from "./profile-form";
import { TagInput } from "./tag-input";

describe("TagInput", () => {
  function Harness({ initial = [] as string[] }) {
    const [values, setValues] = useState(initial);
    return <TagInput id="tags" values={values} onChange={setValues} />;
  }

  it("adds with Enter and comma, ignores duplicates and removes entries", async () => {
    render(<Harness initial={["SQL"]} />);
    const input = screen.getByRole("textbox");
    await userEvent.type(input, "Python{Enter}sql{Enter}Go,");
    expect(screen.getAllByRole("button").map((b) => b.getAttribute("aria-label"))).toEqual(["Remove SQL", "Remove Python", "Remove Go"]);
    await userEvent.click(screen.getByRole("button", { name: "Remove Python" }));
    await userEvent.type(input, "{Backspace}");
    expect(screen.getAllByRole("button")).toHaveLength(1);
  });
});

describe("ProfileForm", () => {
  it("offers saving only after a change and sends the edited profile", async () => {
    const calls = mockApi({ "PUT /api/resume/profile": ({ json }) => ({ body: { ...profile, ...(json as object) } }) });
    renderWithQuery(<ProfileForm profile={profile} />);
    expect(screen.queryByRole("button", { name: "Save profile" })).not.toBeInTheDocument();

    await userEvent.type(screen.getByLabelText("Your skills"), "Docker{Enter}");
    await userEvent.click(screen.getByRole("button", { name: "Remove Analyst" }));
    await userEvent.click(screen.getByRole("switch", { name: "Open to remote work" }));
    await userEvent.click(screen.getByRole("button", { name: "Save profile" }));

    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0]?.json).toMatchObject({ skills: ["Python", "SQL", "Docker"], experience: [], open_to_remote: false });
    // The server rejects fields that it computes itself.
    for (const field of ["email", "experience_summary", "extraction_confidence"]) expect(calls[0]?.json).not.toHaveProperty(field);
  });

  it("shows how reliably the resume was read and saves the matching preferences", async () => {
    const calls = mockApi({ "PUT /api/resume/profile": () => ({ body: profile }) });
    renderWithQuery(<ProfileForm profile={profile} />);
    expect(screen.getByText("Read reliably")).toBeInTheDocument();
    expect(screen.getByText("Little found")).toBeInTheDocument();
    expect(screen.getByLabelText("Years of experience")).toHaveAccessibleDescription(/1 year 2 months, plus 3 months of internships/);
    await userEvent.click(screen.getByRole("checkbox", { name: "Internship" }));
    await userEvent.click(screen.getByRole("switch", { name: "Only recommend jobs at my level" }));
    await userEvent.selectOptions(screen.getByLabelText("Kind"), "internship");
    await userEvent.click(screen.getByRole("button", { name: "Save profile" }));
    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0]?.json).toMatchObject({ preferred_job_types: ["internship"], strict_experience: true, experience: [{ kind: "internship" }] });
  });

  it("discards changes", async () => {
    renderWithQuery(<ProfileForm profile={profile} />);
    await userEvent.type(screen.getByLabelText("Headline"), " II");
    await userEvent.click(screen.getByRole("button", { name: "Discard" }));
    expect(screen.getByLabelText("Headline")).toHaveValue("Data Analyst");
  });
});

describe("RecommendationCard", () => {
  it("shows score, skills, compatibility, priorities and a working link", () => {
    render(
      <RecommendationCard
        item={{ job: employerJob, rank_score: 92.4, priorities: [{ key: "india_location", label: "India", points: 10, maximum: 10, detail: "The workplace is in India" }, { key: "employer_source", label: "Source", points: 0, maximum: 4, detail: "Unused" }], score: 78.4, skill_match_percent: 50, experience_compatibility: "strong", matched_skills: ["SQL"], missing_skills: ["Excel"], created_at: employerJob.first_seen_at }}
      />,
    );
    expect(screen.getByRole("img", { name: "Match score 78 out of 100, Strong match" })).toBeInTheDocument();
    expect(screen.getByRole("meter", { name: "Required skills matched" })).toHaveAttribute("aria-valuenow", "50");
    expect(screen.getByText("Direct employer")).toBeInTheDocument();
    expect(screen.getByText("Listed earlier because:").parentElement).toHaveTextContent(/because: the workplace is in India$/);
    expect(screen.getByRole("link", { name: "All jobs at Northwind Labs" })).toHaveAttribute("href", employerJob.employer_careers_url);
    expect(screen.getByText("Experience fits")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /View details of Data Analyst/ })).toHaveAttribute("href", "/jobs/9");
    expect(screen.getByRole("link", { name: /^Apply/ })).toHaveAttribute("href", employerJob.original_application_url);
  });
});

describe("RequirementsCard", () => {
  it("distinguishes matched, related, listed-only and missing skills", () => {
    const skill = { importance: "required", via: null, demonstrated: false } as const;
    const match = {
      skills: [
        { ...skill, skill: "SQL", status: "matched", via: "PostgreSQL" },
        { ...skill, skill: "Docker", status: "matched" },
        { ...skill, skill: "PyTorch", status: "related", via: "TensorFlow" },
        { ...skill, skill: "Rust", status: "missing" },
      ],
    } as unknown as MatchResult;
    render(<RequirementsCard match={match} />);
    expect(screen.getByText("2 of 4")).toBeInTheDocument();
    expect(screen.getByText("Shown by PostgreSQL")).toBeInTheDocument();
    expect(screen.getByText("Listed, but not shown in your experience")).toBeInTheDocument();
    expect(screen.getByText("You know TensorFlow")).toBeInTheDocument();
    expect(screen.getByText("Not in your profile")).toBeInTheDocument();
  });
});

describe("ExplanationCard", () => {
  const explanation: Explanation = {
    summary: "A fair fit.",
    strengths: ["You know SQL."],
    concerns: [],
    suggestions: [],
    evidence: [],
    generated_by: "rules",
    model: null,
    notice: null,
  };

  it("offers AI only when a provider is available", async () => {
    const onGenerate = vi.fn();
    const { rerender } = render(<ExplanationCard explanation={explanation} llmAvailable={false} busy={false} onGenerate={onGenerate} />);
    expect(screen.getByText("Rule-based")).toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    rerender(<ExplanationCard explanation={explanation} llmAvailable busy={false} onGenerate={onGenerate} />);
    await userEvent.click(screen.getByRole("button", { name: "Explain with AI" }));
    expect(onGenerate).toHaveBeenCalledWith(false);
  });

  it("labels AI text and says when it fell back", () => {
    const { rerender } = render(<ExplanationCard explanation={{ ...explanation, generated_by: "llm", model: "gemini" }} llmAvailable busy={false} onGenerate={vi.fn()} />);
    expect(screen.getByText("AI-generated · gemini")).toBeInTheDocument();
    rerender(<ExplanationCard explanation={{ ...explanation, notice: "The AI provider is unavailable." }} llmAvailable busy={false} onGenerate={vi.fn()} />);
    expect(screen.getByRole("status")).toHaveTextContent("unavailable");
  });
});

describe("DebouncedInput", () => {
  it("reports once after typing stops and follows outside changes", () => {
    vi.useFakeTimers();
    try {
      const onChange = vi.fn();
      const { rerender } = render(<DebouncedInput aria-label="Title" value="" onChange={onChange} />);
      const input = screen.getByLabelText("Title");
      fireEvent.change(input, { target: { value: "da" } });
      fireEvent.change(input, { target: { value: "data" } });
      vi.advanceTimersByTime(400);
      expect(onChange.mock.calls).toEqual([["data"]]);
      rerender(<DebouncedInput aria-label="Title" value="data" onChange={onChange} />);
      rerender(<DebouncedInput aria-label="Title" value="" onChange={onChange} />);
      expect(input).toHaveValue("");
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("Pagination", () => {
  it("is hidden for one page and stops at the ends", async () => {
    const onChange = vi.fn();
    const { rerender, container } = render(<Pagination page={1} pageSize={12} total={12} onChange={onChange} />);
    expect(container).toBeEmptyDOMElement();
    rerender(<Pagination page={1} pageSize={12} total={25} onChange={onChange} />);
    expect(screen.getByRole("button", { name: /Previous/ })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: /Next/ }));
    expect(onChange).toHaveBeenCalledWith(2);
  });
});
