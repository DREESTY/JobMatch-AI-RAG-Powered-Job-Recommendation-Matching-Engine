# JobMatch AI

Find real, current jobs in India, see how well each fits your resume, and apply on the employer's own page.

JobMatch AI is a full-stack job discovery and matching engine. It reads vacancies from the job boards that employers
publish themselves and from public job board APIs, and compares them with your resume. It combines semantic search,
keyword search and a structured comparison of skills, experience and education. An LLM can write the explanations, but
it never decides the score, and everything works without one.

![Recommended jobs](docs/screenshots/recommendations.png)

**Contents:** [Overview](#1-overview) · [Architecture](#2-architecture) · [Features](#3-features) ·
[Direct employers](#4-direct-employer-integration) · [Aggregators](#5-job-aggregators) ·
[Supported systems](#6-supported-applicant-tracking-systems) · [India first](#7-india-first-discovery) ·
[RAG](#8-rag-architecture) · [Hybrid retrieval](#9-hybrid-retrieval) · [Ranking](#10-ranking) ·
[Accounts](#11-authentication-and-account-recovery) · [Database](#12-database-schema) · [API](#13-api) ·
[Configuration](#14-environment-variables) · [Setup](#15-docker-and-local-setup) · [Testing](#16-testing) ·
[Deployment](#17-deployment) · [Security](#18-security-and-privacy) · [Limitations](#19-known-limitations) ·
[Future](#20-possible-improvements)

## 1. Overview

Keyword filters miss suitable jobs that use different words. Pure embedding search finds similar text, but cannot
say whether you meet the requirements. LLM-only matching is hard to reproduce and can invent facts. JobMatch AI
uses each technique for what it does well and shows how the result came about.

```bash
docker compose up --build
```

Open <http://localhost:3000>. The first build downloads PyTorch and the embedding model, so it takes a while. The
first jobs appear within minutes, because the worker starts to read the sources at once.

| | |
|---|---|
| ![Find jobs](docs/screenshots/real-jobs.png) | ![Job details](docs/screenshots/match-detail.png) |
| ![Dashboard](docs/screenshots/dashboard.png) | ![Open jobs by city, category, type and source](docs/screenshots/dashboard-jobs.png) |
| ![Natural-language search](docs/screenshots/job-search.png) | ![Skill gaps](docs/screenshots/skill-gaps.png) |
| ![Score breakdown and evidence](docs/screenshots/match-evidence.png) | ![Resume and profile](docs/screenshots/profile.png) |
| ![AI settings](docs/screenshots/settings.png) | ![Job sources](docs/screenshots/job-sources.png) |
| ![Landing page](docs/screenshots/landing.png) | ![Forgotten password](docs/screenshots/forgot-password.png) |

The end-to-end tests take the screenshots with real jobs and a fictional resume.

## 2. Architecture

```mermaid
flowchart LR
    user([Browser]) --> web["Next.js frontend<br/>pages and /api proxy"]
    web --> api["FastAPI<br/>auth, validation, routes"]

    subgraph backend [Backend]
        api --> services[Services]
        services --> parser["Resume parser<br/>PDF, DOCX"]
        services --> pipeline[RAG pipeline]
        pipeline --> semantic["Semantic search<br/>MiniLM + FAISS"]
        pipeline --> keyword["Keyword search<br/>BM25"]
        semantic --> fusion[Rank fusion]
        keyword --> fusion
        fusion --> ranking[Weighted ranking]
        ranking --> explain[Grounded explanation]
    end

    services --> db[(PostgreSQL)]
    parser --> files[(Resume files)]
    semantic --> index[(Vector index)]
    worker["Worker or cron job<br/>job synchronisation"] --> db
    worker --> board{{"Employer boards<br/>and job board APIs"}}
    services -. live search .-> board
    services -. optional .-> mail{{"Resend<br/>email"}}
    explain -. optional .-> llm{{"Gemini or another<br/>LangChain provider"}}
```

The database is the source of truth. The vector index is a cache of it: before each retrieval its content hashes are
compared with the jobs in the database, and missing or changed jobs are embedded again. A deleted or damaged index
rebuilds itself. With `INDEX_BACKEND=database`, both indexes are tables in PostgreSQL instead; see [Deployment](#17-deployment).

The browser only talks to the Next.js origin, which forwards `/api/*` to the backend. The session is an HTTP-only
cookie, so page scripts cannot read it.

### Technology

| Area | Used |
|---|---|
| Frontend | Next.js (App Router), React, TypeScript, Tailwind CSS, shadcn/ui-style components on Radix UI, Lucide, Recharts, TanStack Query |
| Backend | Python, FastAPI, Pydantic, SQLAlchemy, Alembic |
| Retrieval | Sentence Transformers (`all-MiniLM-L6-v2`) through LangChain, FAISS, own BM25 implementation |
| LLM | LangChain `init_chat_model`; Gemini by default |
| Data | PostgreSQL; SQLite for development without Docker |
| Email | Resend over HTTPS, optional |
| Quality | pytest, Ruff, mypy, Vitest, Testing Library, ESLint, Playwright, GitHub Actions |

### Repository layout

```
backend/
  app/api/           routes and dependencies
  app/services/      use cases
  app/rag/           embeddings, vector and keyword index, fusion, ranking, pipeline
  app/llm/           provider-independent LLM client
  app/resume/        file parsing and information extraction
  app/jobs/          providers, employer directory, synchronisation, eligibility, freshness
  app/worker.py      scheduled synchronisation
  app/repositories/  database queries
  app/models/        database tables
  alembic/           migrations
  data/              directory of employer boards
  tests/             unit and integration tests
frontend/
  src/app/           pages
  src/components/    interface components
  src/lib/           API client, types, hooks
  e2e/               browser tests
```

## 3. Features

- **Direct employer jobs:** vacancies from 100 checked employer boards, with links to the employer's own page.
- **India first:** jobs in India and remote jobs that are open to India come first. If a listing does not say who may
  apply, it is labelled so and not presented as suitable.
- **Early career:** internships, graduate programmes, entry level and junior jobs have their own filters, and a strict mode
  leaves out jobs above your level.
- **Resume parsing:** PDF and DOCX. Jobs, internships, research and academic projects are kept apart, and only jobs count as
  years of experience. Each section shows how reliably it was read, and you can correct everything.
- **Recommendations:** a transparent score, and separately listed reasons for the order.
- **Match analysis:** requirements next to your skills, score breakdown, resume lines next to the job lines they
  resemble, explanation and suggestions.
- **Skill gaps:** missing skills over all your recommendations, ordered by how much each would raise your scores.
- **Natural-language search:** "Data analyst fresher jobs in Hyderabad" becomes a search plus filters. The interface shows how
  the query was understood and says so when it had to drop a condition.
- **Provenance:** every job names its source and type, publication and verification dates, and every place where it is listed.
- **Accounts:** email and password or Google, email confirmation, password reset, and account deletion that removes all data.
- **Own jobs:** CSV upload and a form for jobs that no source has. Only you see them.
- **Source management:** administrators see the state, counts and errors of each source, and check, add or switch off employers.

There is no sample or demo data. While no job has been synchronised, the application says so.

## 4. Direct employer integration

Many employers publish their vacancies through an applicant tracking system (ATS) that offers a **public, documented API**
for each company's board. JobMatch AI reads these boards. Nothing is scraped, and no private endpoint is used.

[`backend/data/company_boards.json`](backend/data/company_boards.json) is the starting directory: 100 boards of employers that
hire in India (for example Paytm, Swiggy, Razorpay, Stripe and Rubrik) and 21 employers on a watch list, such as TCS, Infosys and
Google. The latter have no supported public API, so only their careers page is linked. No board identifier is guessed: a board is
read only after it has answered with that company's jobs.

```bash
python -m app.cli companies list
python -m app.cli companies verify
python -m app.cli companies add --company "Example" --ats greenhouse --identifier example --careers-url https://example.com/careers
```

Administrators can do the same under **Job sources**. Only jobs that are in India, or remote and possibly open to India, are imported.

Every source belongs to one class:

| Class | Meaning | Shown as |
|---|---|---|
| `DIRECT_EMPLOYER` | From the employer's board, and the link leads to the employer's own domain | Direct employer |
| `ATS_EMPLOYER` | From the employer's board, on a page hosted by the ATS | Direct employer |
| `JOB_AGGREGATOR` | From a third-party job board, even if it forwards to the employer | Job board |

If a job is found both ways, the employer's version wins: its text, dates and link replace the copy, and the job board stays
listed as a further source. The application link is the employer's application page, else the employer's job page, else the job board's
link. Links are never constructed. Only `http` and `https` addresses are stored and shown.

**Applying:** "Apply" opens the original page in a new tab. The job page says whether it belongs to the employer or to a third party,
and that you may have to register there. JobMatch AI never submits an application and never sends your resume to anybody.

## 5. Job aggregators

| Source | Tested against the live service | Coverage | Needs |
|---|---|---|---|
| [Himalayas](https://himalayas.app) | Yes, with live search | Remote jobs by country, India by default | nothing |
| [Jobicy](https://jobicy.com) | Yes | Remote jobs worldwide | nothing |
| [Remotive](https://remotive.com) | Yes | Remote jobs worldwide, small public feed | nothing |
| [Arbeitnow](https://www.arbeitnow.com) | Yes | Mostly Germany and Europe | nothing |
| [Adzuna](https://developer.adzuna.com) | **No, needs credentials** | Many countries, including India | `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` |
| [Jooble](https://jooble.org/api/about) | **No, needs credentials** | One country per key | `JOOBLE_API_KEY` |

Adzuna and Jooble follow the official documentation and are tested with simulated responses only.

**Adzuna for India:** register at <https://developer.adzuna.com>, create an application, and set `ADZUNA_APP_ID` and `ADZUNA_APP_KEY`.
`JOB_SYNC_COUNTRIES=IN` (the default) queries the Indian index.
**Jooble for India:** request a key on <https://in.jooble.org/api/about>, because a key works for one domain only, and set
`JOOBLE_API_KEY`. `JOOBLE_DOMAIN=in.jooble.org` and `JOOBLE_LOCATION=India` are the defaults. Restart the backend and the worker.

LinkedIn, Indeed and Glassdoor are not included, because they offer no open job search API that this application could use.

**Read the terms before you publish an instance.** Among other things, Remotive allows only a few requests per day and
no sign-up wall in front of its jobs, Arbeitnow asks for an agreement for commercial use, Himalayas requires its own
link for applications, and Adzuna licenses commercial use. The application is built to respect this: jobs can be read
without an account, sources are named and linked, application links stay unchanged, and there are no copies for search
engines.

## 6. Supported applicant tracking systems

| System | Checked boards | Tested against the live service | Notes |
|---|---:|---|---|
| [Greenhouse](https://developers.greenhouse.io/job-board.html) | 51 | Yes | Often links to the employer's own domain |
| [SmartRecruiters](https://developers.smartrecruiters.com/docs/posting-api) | 21 | Yes | Needs one request per description, so a large board fills over several runs |
| [Ashby](https://developers.ashbyhq.com/docs/public-job-posting-api) | 15 | Yes | |
| [Lever](https://github.com/lever/postings-api) | 12 | Yes | The EU host is supported, but no board in the directory uses it |
| [Workable](https://help.workable.com) | 1 | Yes | |

Recruitee and Personio were examined. Both have public feeds, but no employer with jobs in India was found, so they are not
integrated. Workday offers no documented public API for vacancies and is left out on purpose. A new system is one class in
[`providers/ats.py`](backend/app/jobs/providers/ats.py).

"Tested" refers to 29 December 2026. That day, a synchronisation stored about 1,900 open jobs from employer boards and about 3,100 from job
boards. About 1,650 were in India and 540 remote and open to India. These numbers change every day.

### Synchronisation

- A **worker** process (`python -m app.worker`) looks every minute for sources that are due. Schedule, lock and log are in
  the database, so nothing is lost when it restarts, and two processes never synchronise the same source at once.
- Without a permanent process, let a **cron job** run `python -m app.cli sync --due`, or call
  `POST /api/admin/jobs/sync` with `{"only_due": true}` and the header `X-Sync-Token: <JOB_SYNC_TOKEN>`.
- Requests have timeouts, a minimum distance and a daily limit. Temporary errors are retried with growing delays, and
  `Retry-After` is respected. One failing source or employer does not stop the others.
- Only new and changed jobs are embedded, in the background. Searches do not wait for it.

### Duplicates and freshness

A listing belongs to a known job if the source and external ID are the same, if the link is the same without tracking
parameters, or if company, title and place agree **and** the descriptions are similar. Two different vacancies with the
same title therefore stay apart.

Publication, discovery and last verification are separate dates, and impossible dates are discarded. A job is hidden when its expiry date has
passed, when it is gone from a complete source, or when no source has confirmed it for `JOB_STALE_DAYS`. A failed, empty or
suspiciously small response never closes jobs. Hidden jobs are deleted after `JOB_RETENTION_DAYS`.

The worker also checks a few application links per round, slowly and at most one per site. A link counts as broken only
after repeated clear errors. The job then stays visible with a warning. Addresses that `robots.txt` excludes are not requested, and a site that
refuses automated requests is not treated as broken.

## 7. India-first discovery

- **Default:** search and lists start with "India and remote for India". You can choose only workplaces in India, only
  remote jobs, or anywhere. City and state filters know spellings such as Bangalore and Gurgaon.
- **Remote eligibility** is one of *worldwide*, *open to India*, *certain countries* or *not stated*. It is read from the listing.
  "Remote" alone does not say who may apply, so such a job is marked as **not stated** and is ranked behind clear ones.
- **Experience:** levels are intern, entry, junior, mid, senior and lead. "Early career" leaves out jobs that ask for more than two
  years, even if they are filed under entry level. **Only recommend jobs at my level** in the profile leaves out other levels and
  kinds of employment. Jobs that do not state them stay in.
- **Missing values stay missing** and are shown as "not stated".

Queries that are understood, for example:

> Python developer internship in Bengaluru · Data analyst fresher jobs in Hyderabad · AI engineer entry-level jobs in India ·
> NLP research internships · Junior backend developer in Pune · Remote machine learning jobs open to India

If the right place has no job for the occupation, the search widens step by step and says so. A support job in Pune is no
answer to a search for a backend developer in Pune.

## 8. RAG architecture

1. **Index.** Each job becomes an overview passage (title, category, level, skills) and passages of about 700
   characters from its description. They are embedded and stored in FAISS.
2. **Represent the candidate.** The profile becomes passages for the overview, each experience and project bullet,
   and education. Name, email and phone are not part of it.
3. **Retrieve.** Semantic and keyword search each rank the catalogue. The two lists are fused, and the best 100 jobs
   continue.
4. **Rank.** Each remaining job gets the score described below.
5. **Explain.** The explanation is built from the comparison and from the retrieved resume and job passages.

### Grounded explanations

The LLM receives the computed comparison and the retrieved passages, and must return structured output, which is
validated. Quotes that do not occur in the resume or job are removed, and so are strengths that claim a missing skill.
Timeouts and temporary errors are retried. If the provider still fails, or no key is set, a rule-based explanation is
shown and labelled as such. AI text is requested only when a user clicks the button, and it is cached.

The settings show the provider, the model and whether AI is available. If the key is missing, they name the variable that the
operator has to set, never its value.

## 9. Hybrid retrieval

- **Semantic:** cosine similarity between candidate and job passages. A job counts with its best passage.
- **Keyword:** Okapi BM25 (`k1 = 1.5`, `b = 0.75`), which rewards exact terms such as product names.
- **Fusion:** weighted reciprocal rank fusion by default:

  `fused(job) = 0.6 / (60 + semantic rank) + 0.4 / (60 + keyword rank)`

  It uses ranks, because cosine and BM25 values are not comparable. `HYBRID_STRATEGY=weighted` uses a weighted sum of
  min-max normalised scores instead.

Natural-language search uses the same retrieval. Skills, level, employment type, location and remote work found in the query
become filters, and job titles that name the occupation rank higher.

## 10. Ranking

```
score = 100 × Σ(wᵢ × sᵢ) / Σ(wᵢ)      over the components that apply, with 0 ≤ sᵢ ≤ 1
```

| Component | Weight | Value |
|---|---:|---|
| Semantic similarity | 0.30 | For each job passage, the cosine similarity of the closest candidate passage; averaged, then scaled |
| Required skills | 0.30 | (matched + 0.4 × related) / all required |
| Preferred skills | 0.08 | The same for preferred skills |
| Relevant experience | 0.12 | 60% years compared with the requirement, 40% similarity of past work to the job |
| Education | 0.06 | 1 if the level is met, 0.5 one level below, 0.2 further below, 0 without a degree |
| Location | 0.06 | 1 for a preferred location, or remote if you are open to it; otherwise 0 |
| Seniority level | 0.08 | 1 for the same level, 0.6 one step away, 0.25 two steps, otherwise 0 |

- A component without information, such as a job that states no education, is left out. It neither helps nor hurts.
- "Related" means a comparable tool, for example TensorFlow where PyTorch is asked for. "Matched" includes skills
  that prove another, for example PostgreSQL proves SQL.
- Cosine similarity is scaled from the model's typical range (0.25 to 0.75 for MiniLM) to 0–1. The range is a
  heuristic, chosen by looking at sample jobs.
- Change the defaults with `RANKING_WEIGHTS`. Each user can also set personal weights in the settings.

**The score describes fit. It is not a probability of being hired**, and it has not been evaluated against hiring outcomes.


### Recommendation ranking priorities

The order also considers what matters for a search in India. These points are **added after the score, never mixed into it**, and
each job lists them separately:

| Priority | Up to | Given for |
|---|---:|---|
| India location | 10 | Workplace in India, preferably at a preferred place; less for remote jobs open to India |
| Level and type | 8 | Your level, and the kinds of employment that you look for |
| Employer source | 4 | Published by the employer |
| Freshness | 3 | Recent publication |

Change them with `RANKING_PRIORITIES`. Jobs that cannot be taken from India are not recommended, unless you named their country as a
preferred location.

## 11. Authentication and account recovery

- Sessions are signed tokens in an HTTP-only cookie. Passwords are hashed and must have at least 8 characters, with letters and
  digits or symbols.
- **Forgotten password:** the login page leads to a form that always gives the same answer, whether or not the account exists. The
  link works once, for 30 minutes. A new password ends all sessions and is confirmed by email.
- **Email confirmation:** new users get a link, which can be sent again. Everything works without confirming, and accounts from
  before this feature stay usable.
- **Accounts that only use Google** have no password here. The email then says so and points to "Continue with Google". JobMatch AI
  cannot reset a Google password. Accounts with both ways to sign in can reset their password as usual.
- Only hashes of the tokens are stored. In links, the token is behind the `#`, which browsers do not send to servers, so that
  it does not get into logs. Requests are limited per address and client.

### Email with Resend

1. Create an account at [resend.com](https://resend.com).
2. Under **Domains**, add your domain and create the DNS records shown there. Wait until it is verified.
3. Under **API Keys**, create a key with the permission "Sending access".
4. Set `RESEND_API_KEY`, `EMAIL_FROM` (for example `JobMatch AI <no-reply@your-domain.example>`) and `APP_BASE_URL`, and restart.

A failed delivery is tried once more if that can help, without sending the message twice. Delivery with a real key has not been tested;
requests to Resend are tested with simulated responses.

Without these settings, a **development** server writes each email to `storage/outbox`. Read the last one with
`docker compose exec backend python -m app.cli outbox`. In **production**, the affected requests fail with a clear configuration error, and
no link is written anywhere.

### Sign-in with Google

Optional. Without credentials, email and password work as they are; a development server shows the button switched off.

1. Create or choose a project in the [Google Cloud console](https://console.cloud.google.com/).
2. Open **Google Auth Platform**, enter the app name, your support address and the audience "External". The scopes `openid`, `email` and `profile`
   are enough.
3. While the app is in testing, add your own address under **Audience → Test users**. Publish the app to let everybody in.
4. Under **Clients**, create a client of the type **Web application** with these values:
   - Authorised JavaScript origin: `http://localhost:3000`
   - Authorised redirect URI: `http://localhost:3000/api/auth/google/callback`

   For a public server, add the same two with its address, such as `https://jobs.example.com/api/auth/google/callback`.
5. Set `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`, and `GOOGLE_REDIRECT_URI` if it is not `APP_BASE_URL` + `/api/auth/google/callback`. Restart.

How it works: the authorisation code flow with PKCE, `state` and `nonce`. The server checks the signature, issuer, audience, expiry and nonce of
the ID token, and accepts only addresses that Google has verified. Accounts are recognised by Google's permanent identifier, not by the address.

If an account with the same address already exists, it is **not** connected automatically, because that would let whoever holds the address at
Google take over the account. Its password has to be entered once. Profile and resume stay. Without a password, deleting an account needs
a sign-in with Google within the last 15 minutes.

The flow is tested with a simulated Google and really signed tokens. A sign-in with real Google credentials has not been tested.

## 12. Database schema

```mermaid
erDiagram
    users ||--o| candidate_profiles : has
    candidate_profiles ||--o{ candidate_chunks : "is split into"
    users ||--o{ account_tokens : receives
    users ||--o{ jobs : imports
    users ||--o{ recommendations : receives
    jobs ||--o{ recommendations : "appears in"
    jobs ||--o{ job_sources : "is listed at"
    users ||--o{ match_explanations : requests
    jobs ||--o{ match_explanations : "is explained by"

    users { int id PK
            string email UK
            string password_hash "null for Google only"
            string google_sub
            datetime email_verified_at
            int token_version
            json ranking_weights }
    candidate_profiles { int id PK
            int user_id FK
            json skills
            json experience
            json education
            float years_experience
            string content_hash }
    candidate_chunks { int id PK
            int profile_id FK
            string section
            text text
            bytes embedding }
    jobs { int id PK
            int owner_id FK "null = shared"
            string title
            text description
            json required_skills
            string original_application_url
            datetime source_published_at
            datetime last_verified_at
            bool is_active
            string source_type "employer, ATS or aggregator"
            string cities
            string remote_scope
            bool india_eligible "null = not stated"
            string link_status
            string content_hash }
    job_sources { int id PK
            int job_id FK
            string provider
            string source_type
            string external_id
            datetime last_seen_at
            bool is_active }
    provider_states { string provider PK
            bool enabled
            datetime locked_at
            int consecutive_failures }
    sync_runs { int id PK
            string provider
            string status
            int created
            string error }
    recommendations { int id PK
            int user_id FK
            int job_id FK
            float score
            float rank_score
            json match }
    match_explanations { int id PK
            int user_id FK
            int job_id FK
            string cache_key
            json explanation }
    company_boards { int id PK
            string company
            string ats "null = watch list"
            string identifier
            string status
            bool enabled }
    account_tokens { int id PK
            int user_id FK
            string purpose
            string token_hash UK
            datetime expires_at
            datetime used_at }
```

Jobs with an owner are visible to that user only. `provider_states` and `sync_runs` hold the schedule and the log. Migrations run
when the backend starts.

**Upgrading:** migration `0003` adds the employer directory, eligibility, provenance and account tokens, and deletes the synthetic
demo jobs of earlier versions with their recommendations. Real jobs, users, profiles and resumes are kept. Make a backup first:

```bash
docker compose exec -T db pg_dump -U jobmatch -Fc jobmatch > jobmatch.dump
```

## 13. API

Interactive documentation: `/api/docs`. All paths start with `/api`. Reading and searching jobs works
without an account. The rest needs the session cookie or an `Authorization: Bearer` token, and `/admin` an administrator.

| Method and path | Purpose |
|---|---|
| `POST /auth/register`, `/auth/login`, `/auth/logout` | Create, start and end sessions |
| `GET /auth/me` | Current user |
| `GET /auth/options` | Whether sign-in with Google is set up |
| `GET /auth/google/start`, `/auth/google/callback` | Sign in with Google. The browser opens them. |
| `POST /auth/google/link` | Connect Google to an existing account with its password |
| `POST /auth/forgot-password` | Email a reset link. The answer is the same for unknown addresses. |
| `GET /auth/verify-reset-token` | Check a link; the token is sent in the header `X-Reset-Token` |
| `POST /auth/reset-password` | Set a new password and end all sessions |
| `POST /auth/verify-email`, `/auth/resend-verification` | Confirm the address; send the link again |
| `PUT /account`, `POST /account/password`, `POST /account/delete` | Manage the account |
| `GET, PUT /account/settings` | Ranking weights and AI explanations |
| `POST /resume/upload` | Upload and parse a PDF or DOCX |
| `GET, PUT /resume/profile` | Read and correct the profile |
| `DELETE /resume/file` | Delete the stored file, keep the profile |
| `GET, POST /jobs` | List with filters; add a job |
| `GET, DELETE /jobs/{id}` | Read a job; delete one of your own |
| `GET /jobs/facets` | Values for the filters |
| `POST /jobs/search` | Natural-language search |
| `POST /jobs/search/live` | Search the job boards directly and store the results |
| `GET /jobs/sources`, `/jobs/sync/status`, `/jobs/statistics` | Sources, last synchronisation, numbers from the database |
| `GET /jobs/companies` | Employer directory |
| `POST /jobs/ingest` | Import from CSV |
| `GET /admin/jobs/providers`, `PUT /admin/jobs/providers/{key}` | State of each provider; switch it on or off |
| `GET, POST /admin/jobs/companies`, `PUT /admin/jobs/companies/{id}` | Employer boards: list, add after a check, switch on or off |
| `POST /admin/jobs/companies/{id}/verify` | Check a board now |
| `POST /admin/jobs/sync` | Start a synchronisation (also with `X-Sync-Token`) |
| `GET /admin/jobs/sync/logs` | Log with counts and errors |
| `POST /recommendations/generate` | Compute recommendations |
| `GET /recommendations` | List with filters, sorting and pagination |
| `GET /recommendations/{job_id}` | Match analysis of one job |
| `POST /analysis/match` | Match analysis with an AI explanation |
| `GET /analysis/skill-gaps`, `/analysis/dashboard` | Aggregated analyses |
| `GET /health` | Status, active embedding model, index size |

Errors have the form `{"detail": "...", "code": "..."}`, plus `errors` with field names for invalid input.

## 14. Environment variables

All settings are environment variables, documented in [.env.example](.env.example). Copy it to `.env`, which Git ignores.

| Variable | Default | Meaning |
|---|---|---|
| `ENVIRONMENT` | `development` | `production` requires `JWT_SECRET`, and password reset needs an email provider |
| `JWT_SECRET` | random per start | Signs sessions. Required in production. |
| `DATABASE_URL` | SQLite file | PostgreSQL connection |
| `APP_BASE_URL` | `http://localhost:3000` | Address of the frontend, for links in emails |
| `RESEND_API_KEY`, `EMAIL_FROM` | none | Send account emails |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | none | Enable [sign-in with Google](#sign-in-with-google) |
| `GOOGLE_REDIRECT_URI` | from `APP_BASE_URL` | Must be registered at Google |
| `GEMINI_API_KEY` | none | Enables AI explanations. Create one in [Google AI Studio](https://aistudio.google.com/apikey). |
| `LLM_FALLBACK_MODEL` | `gemini-3.5-flash-lite` with Gemini | Answers if the first model is overloaded or out of quota; `none` switches it off |
| `LLM_PROVIDER`, `LLM_MODEL` | `google_genai`, `gemini-3.8-flash` | Any LangChain chat provider. Others need their integration package and key variable. |
| `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` | none | Enable Adzuna |
| `JOOBLE_API_KEY`, `JOOBLE_DOMAIN`, `JOOBLE_LOCATION` | none, `in.jooble.org`, `India` | Enable Jooble |
| `JOB_SYNC_COUNTRIES` | `IN` | Countries to query at Himalayas and Adzuna |
| `JOB_SYNC_QUERIES` | technical roles, including early career | What to query at Himalayas, Adzuna and Jooble |
| `JOB_SYNC_MAX_PAGES` | 3 | Pages per query or feed |
| `JOB_STALE_DAYS`, `JOB_RETENTION_DAYS` | 21, 30 | When to hide and when to delete jobs |
| `JOB_LINK_CHECKS_ENABLED` | `true` | Check application links slowly |
| `JOB_SYNC_TOKEN` | none | Lets an external scheduler start synchronisations |
| `RANKING_WEIGHTS`, `RANKING_PRIORITIES` | see [Ranking](#10-ranking) | JSON overrides |
| `EMBEDDING_PROVIDER` | `sentence-transformers` | `onnx` is the same model without PyTorch; `hashing` needs no model, but only matches words |
| `INDEX_BACKEND` | `files` | `database` keeps the search indexes in PostgreSQL with pgvector |
| `SUPABASE_URL`, `SUPABASE_SECRET_KEY`, `RESUME_BUCKET` | none, none, `resumes` | Keep resumes in a private bucket instead of on the disk |
| `MIN_RECOMMENDATION_SCORE` | 50 | Jobs with a lower score are not recommended |
| `BACKEND_URL` | `http://localhost:8000` | Where the frontend forwards `/api`. **Read at build time.** |

## 15. Docker and local setup

`docker compose up --build` starts PostgreSQL, the API, the worker and the frontend. To become an administrator, register, then run

```bash
docker compose exec backend python -m app.cli admin you@example.com
```

Without Docker, you need Python 3.11 to 3.13 and Node.js 22.

**Backend**, on <http://localhost:8000>:

```bash
cd backend
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload
```

Without `DATABASE_URL`, a SQLite file in `backend/storage` is used. The embedding model (about 90 MB) is downloaded on
the first start.

**Frontend**, on <http://localhost:3000>:

```bash
cd frontend
npm install
npm run dev
```

**Command line** (in `backend`): `python -m app.cli sync` (`--due`, `--provider greenhouse`), `companies`, `admin EMAIL`
(`--revoke`), `outbox`, `ingest jobs.csv`, `reindex`, and `work` for one round of the worker. For continuous synchronisation, run `python -m app.worker`.

## 16. Testing

```bash
# backend
pytest                    # everything; "-m 'not model'" skips the test that loads the real model
ruff check . && ruff format --check . && mypy app

# frontend
npm test
npm run lint && npm run typecheck && npm run build
npm run e2e               # needs the running application; first: npx playwright install chromium
```

Set `TEST_DATABASE_URL` to an **empty, disposable** PostgreSQL database with pgvector to run the integration tests there. They delete its
contents. Test jobs exist only in test databases, or as private jobs of the temporary user of a browser test.

The browser tests also follow the emailed links if they may read the development outbox:
`E2E_OUTBOX_COMMAND="docker compose exec -T backend python -m app.cli outbox"`. CI runs everything, including the browser tests against
the Docker setup.

No test contacts a job board. To check the real APIs, with small requests: `LIVE_PROVIDER_TESTS=1 pytest tests/live`

## 17. Deployment

The application runs on free plans, without a domain of your own. All parts are needed:

| Part | Host | Configuration |
|---|---|---|
| Website | Vercel | root directory `frontend`, variable `BACKEND_URL` |
| API | Render, free web service | [render.yaml](render.yaml), [Dockerfile.hosted](backend/Dockerfile.hosted) |
| Database and resume files | Supabase | PostgreSQL with pgvector, a private bucket |
| Worker | GitHub Actions, planned twice an hour | [sync.yml](.github/workflows/sync.yml) |

A free server has 512 MB of memory and no disk. The hosted image therefore runs the embedding model with ONNX instead of
PyTorch (same model, same vectors) and keeps the vector and keyword indexes in PostgreSQL (same formulas, exact search).

1. **Supabase.** Create a project and switch the *Data API* off, since only the backend uses the database. From *Connect*, copy the
   **Session pooler** connection string and append `?sslmode=require`. From *Settings → API Keys*, copy a secret key.
2. **Render.** *New → Blueprint*, choose the repository and enter the requested values. The address of
   the website is in `render.yaml` (`APP_BASE_URL` and `CORS_ORIGINS`), so put your own there. The API migrates the database and creates the private bucket when it starts.
3. **Vercel.** Import the repository with the root directory `frontend` and set `BACKEND_URL` to the address of the API. It is read at build
   time, so redeploy after changing it.
4. **GitHub.** Under *Settings → Secrets and variables → Actions*, add the secret `DATABASE_URL` (as for Render).
   Without it, the worker fails with an explanation. Start the workflow *Job sync* once by hand. The first run imports and indexes everything, which can take an hour.
5. **Google** (optional). Add the address of the website as an authorised origin, and
   `https://YOUR-SITE/api/auth/google/callback` as a redirect address, to the OAuth client.

Both hosts deploy `main` automatically, Render only after CI has passed. Run one instance of the API, because the rate limits live in its memory.

**Limits of the free plans** (December 2026). Render stops the API after 15 minutes without visitors, and waking it takes one to three minutes.
Supabase offers 500 MB of database, 1 GB of files and 5 GB of traffic per month, has no backups, and pauses projects without
activity. GitHub starts scheduled workflows when it has capacity, in practice every five to seven hours,
and stops schedules in repositories without commits for 60 days. Vercel's free plan is for non-commercial use.
Without a domain there is no email: password reset answers with an explanation, and everything else works.

**With more memory** (about 2 GB) and a disk, use the default [Dockerfile](backend/Dockerfile), `python -m app.worker` as a second service, and a volume at `/data`.

**Secrets** such as `GEMINI_API_KEY` belong into the environment settings of the backend's host. Never commit them, and never set them for the
frontend or with the prefix `NEXT_PUBLIC_`, which would publish them.

## 18. Security and privacy

- Resumes, profiles and imported jobs are visible to their owner only. Deleting the account deletes them.
- Uploads are limited in size and checked by content, not only by name.
- Secrets come from the environment. The interface shows the names of missing settings, never values.
- The AI provider gets the profile and the job only when a user asks for an explanation, without name, email or phone number.
- Job sources get search words at most, never anything about a user.
- Emails, tokens, passwords and resume texts are not logged, and errors do not reveal internals.

## 19. Known limitations

- Direct coverage is limited to employers with a supported public board. Large Indian IT companies and public institutions
  mostly have none, so they are only linked.
- Resume parsing uses rules for English resumes. Scanned PDFs are rejected with an explanation, since there is no OCR.
  Unusual layouts need manual correction.
- Place, level, eligibility and skills are read from text by rules when a source does not state them, and can be wrong.
- Skills are recognised from a built-in list focused on technology and data jobs. Other skills can be entered by
  hand and match only by name. The default embedding model is made for English.
- Ranking weights, priorities and similarity ranges are reasoned defaults. There is no labelled data set, so no accuracy figures are given.
- The search is exact, without an approximate index. This suits thousands of jobs, not millions.
- Himalayas asks for a free Himalayas account before you can apply there.
- Adzuna, Jooble, Resend and sign-in with Google have not been tested with real credentials.
- The provider terms were read in December 2026 and may change.

## 20. Possible improvements

- More systems with public feeds, such as Recruitee and Personio, once employers in India use them
- Learn ranking weights from user feedback, and evaluate them on labelled matches
- Multilingual embeddings and OCR
- `pgvector` for several backend instances
- Notifications about new matching jobs
