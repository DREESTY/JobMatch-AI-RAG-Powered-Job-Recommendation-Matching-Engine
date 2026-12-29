import { ArrowRight, Check, FileText, Layers, ListChecks, Search, TrendingUp, X } from "lucide-react";
import Link from "next/link";

import { Logo } from "@/components/logo";
import { Meter } from "@/components/meter";
import { ScoreRing } from "@/components/score-ring";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

const STEPS = [
  { icon: FileText, title: "Upload your resume", text: "PDF or DOCX. Skills, experience and education become a profile that you can correct." },
  { icon: Layers, title: "Two searches, one ranking", text: "Semantic search finds jobs that mean the same thing. Keyword search catches exact skills." },
  { icon: ListChecks, title: "See the reasons", text: "Each score splits into its parts, with lines from your resume next to lines from the job." },
  { icon: TrendingUp, title: "Close the right gaps", text: "Find out which missing skill would raise your scores the most, across all your matches." },
];

const WEIGHTS = [
  ["Semantic similarity", 30],
  ["Required skills", 30],
  ["Relevant experience", 12],
  ["Preferred skills", 8],
  ["Seniority level", 8],
  ["Education", 6],
  ["Location", 6],
] as const;

export default function LandingPage() {
  return (
    <div className="bg-card">
      <div className="bg-navy text-white [background-image:radial-gradient(60rem_30rem_at_85%_-10%,#5b38d8aa,transparent),radial-gradient(40rem_24rem_at_0%_110%,#3a2b9e88,transparent)]">
        <header className="mx-auto flex max-w-6xl items-center justify-between px-5 py-5">
          <Logo />
          <nav className="flex items-center gap-2">
            <Button asChild variant="ghost" className="text-white hover:bg-white/10">
              <Link href="/login">Log in</Link>
            </Button>
            <Button asChild variant="light" className="hidden sm:inline-flex">
              <Link href="/register">Create account</Link>
            </Button>
          </nav>
        </header>
        <main className="mx-auto grid max-w-6xl items-center gap-14 px-5 pt-14 pb-24 lg:grid-cols-[1.1fr_1fr] lg:pt-20 lg:pb-32">
          <div>
            <h1 className="text-4xl leading-[1.08] font-extrabold sm:text-[56px]">Find jobs that fit, and see why they do.</h1>
            <p className="mt-6 max-w-xl text-lg leading-relaxed text-white/75">
              JobMatch AI compares your resume with every job in its catalogue, ranks the best fits and shows the evidence behind each score.
            </p>
            <div className="mt-9 flex flex-wrap gap-3">
              <Button asChild size="lg" variant="light">
                <Link href="/register">
                  Match my resume <ArrowRight aria-hidden />
                </Link>
              </Button>
              <Button asChild size="lg" variant="ghost" className="text-white ring-1 ring-white/25 hover:bg-white/10">
                <Link href="/jobs">Browse jobs</Link>
              </Button>
            </div>
          </div>
          <ExampleMatch />
        </main>
      </div>

      <section id="how" className="mx-auto max-w-6xl scroll-mt-8 px-5 py-20 sm:py-24">
        <h2 className="max-w-xl text-3xl font-extrabold sm:text-4xl">From resume to shortlist</h2>
        <ol className="mt-12 grid gap-x-8 gap-y-10 sm:grid-cols-2 lg:grid-cols-4">
          {STEPS.map(({ icon: Icon, title, text }) => (
            <li key={title}>
              <span className="grid size-11 place-items-center rounded-xl bg-primary-soft text-primary">
                <Icon className="size-5" aria-hidden />
              </span>
              <h3 className="mt-4 font-bold">{title}</h3>
              <p className="mt-2 text-[15px] leading-relaxed text-muted-foreground">{text}</p>
            </li>
          ))}
        </ol>
      </section>

      <section className="border-y bg-background">
        <div className="mx-auto grid max-w-6xl gap-12 px-5 py-20 sm:py-24 lg:grid-cols-2 lg:gap-20">
          <div>
            <h2 className="text-3xl font-extrabold sm:text-4xl">The formula is not a secret</h2>
            <p className="mt-5 leading-relaxed text-muted-foreground">
              These are the default weights behind every match score. You can change them in your settings, for instance if location matters more to you than seniority.
            </p>
            <p className="mt-4 leading-relaxed text-muted-foreground">
              If a job leaves something out, such as an education requirement, that part is skipped instead of counting for or against you. The score describes fit. It does not predict whether you will be hired.
            </p>
          </div>
          <dl className="space-y-4">
            {WEIGHTS.map(([label, weight]) => (
              <div key={label}>
                <div className="mb-1.5 flex justify-between text-sm font-semibold">
                  <dt>{label}</dt>
                  <dd className="tabular-nums">{weight}%</dd>
                </div>
                <div className="h-2 rounded-full bg-primary-soft" aria-hidden>
                  <div className="h-full rounded-full bg-primary" style={{ width: `${(weight / 30) * 100}%` }} />
                </div>
              </div>
            ))}
          </dl>
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-5 py-20 text-center">
        <h2 className="text-3xl font-extrabold">Start with the resume you have</h2>
        <p className="mx-auto mt-4 max-w-lg text-muted-foreground">
          Jobs come straight from employers&apos; own job boards and from public job boards, with India first. Every one links to the original listing.
        </p>
        <Button asChild size="lg" className="mt-8">
          <Link href="/register">Create an account</Link>
        </Button>
      </section>
      <footer className="border-t">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-5 py-8 text-sm text-muted-foreground">
          <Logo className="text-base text-foreground" />
          <a className="font-semibold hover:text-primary" href="https://github.com/DREESTY/JobMatch-AI-RAG-Powered-Job-Recommendation-Matching-Engine">
            Source code
          </a>
        </div>
      </footer>
    </div>
  );
}

function ExampleMatch() {
  return (
    <figure aria-label="Example of a match" className="rounded-3xl bg-white p-6 text-foreground shadow-[0_30px_80px_-20px_rgb(0_0_0/0.5)]">
      <div className="flex items-start justify-between gap-4">
        <div>
          <p className="text-lg font-bold">Data Analyst</p>
          <p className="text-sm text-muted-foreground">Example job, Pune</p>
        </div>
        <ScoreRing score={78} size={68} />
      </div>
      <div className="mt-5">
        <div className="mb-1.5 flex justify-between text-sm font-semibold">
          <span>Required skills</span>
          <span>3 of 4</span>
        </div>
        <Meter value={75} label="Required skills matched" />
      </div>
      <div className="mt-4 flex flex-wrap gap-1.5">
        {["SQL", "Excel", "Python"].map((skill) => (
          <Badge key={skill} tone="success">
            <Check aria-hidden /> {skill}
          </Badge>
        ))}
        <Badge tone="outline">
          <X aria-hidden /> Power BI
        </Badge>
      </div>
      <div className="mt-5 grid gap-3 rounded-2xl bg-background p-4 text-[13px] leading-relaxed sm:grid-cols-2">
        <p>
          <span className="mb-1 flex items-center gap-1.5 font-bold">
            <FileText className="size-3.5 text-primary" aria-hidden /> Your resume
          </span>
          “Wrote SQL queries to reconcile sales data from three systems.”
        </p>
        <p>
          <span className="mb-1 flex items-center gap-1.5 font-bold">
            <Search className="size-3.5 text-primary" aria-hidden /> The job
          </span>
          “Clean and reconcile data from several source systems.”
        </p>
      </div>
      <figcaption className="mt-4 text-xs text-muted-foreground">Illustrative example, not a real job.</figcaption>
    </figure>
  );
}
