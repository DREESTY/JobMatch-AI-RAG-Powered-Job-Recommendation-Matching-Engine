# JobMatch AI

Find real, current jobs, see how well each fits your resume, and apply on the original site.

JobMatch AI is a full-stack job discovery and matching engine. It collects open vacancies from public job board
APIs and compares them with your resume. It combines semantic search, keyword search and structured
comparison of skills, experience and education. An LLM can write the explanations, but it never decides the
score, and everything works without one.

![Match details](docs/screenshots/match-detail.png)

## The problem

Keyword filters miss suitable jobs that use different words. Pure embedding search finds similar text, but cannot
say whether you meet the requirements. LLM-only matching is hard to reproduce and can invent facts. JobMatch AI
uses each technique for what it does well and shows how the result came about.

## Features

- **Accounts and profiles:** registration, login, editable profile, account deletion that removes all data.
- **Resume parsing:** PDF and DOCX. Extracts skills, education, experience, projects and certifications, which
  you can correct.
- **Real job discovery:** scheduled synchronisation from documented job board APIs, merged across sources and checked
  for freshness. Every job names its source and links to the original application page. Browsing needs no account.
- **Own jobs:** CSV upload and a form for single jobs that no connected board has.
- **Recommendations:** hybrid retrieval and a transparent score, with filters, sorting and pagination.
- **Match analysis:** requirement-by-requirement comparison, score breakdown, resume lines next to the job lines they
  resemble, explanation and suggestions.
- **Skill gaps:** missing skills over all your recommendations, ordered by how much each would raise your scores.
- **Natural-language search:** "Data Analyst Intern in Bangalore" becomes a search plus filters, and the interface
  shows how the query was understood. A button searches the job boards directly for more.
- **Dashboard and settings:** charts from your own data, adjustable ranking weights, a switch for AI explanations.
- **Source management:** administrators see the state, counts and errors of each job board, start a synchronisation and
  switch sources off.

> **Demo data.** The repository also contains 108 **synthetic** jobs. They are never mixed with real ones: search,
> recommendations and statistics leave them out unless you switch to "Demo data", where each carries a DEMO badge.
> Set `SEED_DEMO_JOBS=false` to leave them out completely.

## Screenshots

| | |
|---|---|
| ![Real jobs](docs/screenshots/real-jobs.png) | ![Job sources](docs/screenshots/job-sources.png) |
| ![Dashboard](docs/screenshots/dashboard.png) | ![Recommendations](docs/screenshots/recommendations.png) |
| ![Job search](docs/screenshots/job-search.png) | ![Skill gaps](docs/screenshots/skill-gaps.png) |
| ![Score breakdown](docs/screenshots/match-evidence.png) | ![Profile](docs/screenshots/profile.png) |
| ![Landing page](docs/screenshots/landing.png) | ![Settings](docs/screenshots/settings.png) |

The screenshots are taken by the end-to-end tests, with a fictional resume. Apart from the first row, they
show the synthetic demo jobs.

## Quick start

With [Docker](https://docs.docker.com/get-docker/):

```bash
docker compose up --build
```

Open <http://localhost:3000>. The API documentation is at <http://localhost:8000/api/docs>. The first build
downloads PyTorch and the embedding model, so it takes a while. The worker starts to collect real jobs at once; the first ones appear within a minute.

For AI-written explanations, copy `.env.example` to `.env`, set `GEMINI_API_KEY`, and start again.

## Architecture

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
    worker --> board{{"Job board APIs"}}
    services -. live search .-> board
    explain -. optional .-> llm{{"Gemini or another<br/>LangChain provider"}}
```

The database is the source of truth. The vector index is a cache of it: before each retrieval its content hashes are
compared with the jobs in the database, and missing or changed jobs are embedded again. A deleted or damaged index
rebuilds itself.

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
| Quality | pytest, Ruff, mypy, Vitest, Testing Library, ESLint, Playwright, GitHub Actions |

### Repository layout

```
backend/
  app/api/           routes and dependencies
  app/services/      use cases
  app/rag/           embeddings, vector and keyword index, fusion, ranking, pipeline
  app/llm/           provider-independent LLM client
  app/resume/        file parsing and information extraction
  app/jobs/          providers, synchronisation, normalisation, deduplication, freshness
  app/worker.py      scheduled synchronisation
  app/repositories/  database queries
  app/models/        database tables
  alembic/           migrations
  data/              synthetic demo jobs
  tests/             unit and integration tests
frontend/
  src/app/           pages
  src/components/    interface components
  src/lib/           API client, types, hooks
  e2e/               browser tests
```

## Real job discovery

```mermaid
flowchart LR
    fetch["Fetch<br/>pages, retries, rate limits"] --> clean["Normalise<br/>place, level, skills, pay"]
    clean --> merge["Deduplicate<br/>across sources"]
    merge --> store[(Database)]
    store --> fresh["Freshness<br/>close, expire, hide"]
    store --> index["Index<br/>new and changed jobs only"]
    index --> use["Search and<br/>recommendations"]
```

### Providers

| Provider | Status | Coverage | Interval | Needs |
|---|---|---|---|---|
| [Arbeitnow](https://www.arbeitnow.com) | Operational | Mostly Germany and Europe, UK | 6 h | nothing |
| [Himalayas](https://himalayas.app) | Operational, with live search | Remote jobs, by country (`JOB_SYNC_COUNTRIES`) | 6 h | nothing |
| [Jobicy](https://jobicy.com) | Operational | Remote jobs worldwide | 6 h | nothing |
| [Remotive](https://remotive.com) | Operational | Remote jobs worldwide, small public feed | 8 h | nothing |
| [Adzuna](https://developer.adzuna.com) | **Awaiting credentials** | Many countries, including India | 12 h | `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` |
| [Jooble](https://jooble.org/api/about) | **Awaiting credentials** | One country per key | 12 h | `JOOBLE_API_KEY` |

"Operational" means tested against the live API on 26 December 2026. The Adzuna and Jooble integrations follow the
official documentation and are tested with simulated responses only. They have **not** been run with real credentials.

Only documented public APIs are used, never scraped pages. LinkedIn, Indeed and Glassdoor are not included, because they
offer no open job search API that this application could use.

**Read the terms before you publish an instance.** Among other things, Remotive allows only a few requests per day and
no sign-up wall in front of its jobs, Arbeitnow asks for an agreement for commercial use, Himalayas requires its own
link for applications, and Adzuna licenses commercial use. The application is built to respect this: jobs can be read
without an account, sources are named and linked, application links stay unchanged, and there are no copies for search
engines.

### Synchronisation

- A **worker** process (`python -m app.worker`) looks every minute for providers that are due. Schedule, lock and log are in
  the database, so nothing is lost when it restarts, and two processes never synchronise the same provider at once.
- Without a permanent process, let a **cron job** run `python -m app.cli sync --due`, or call
  `POST /api/admin/jobs/sync` with `{"only_due": true}` and the header `X-Sync-Token: <JOB_SYNC_TOKEN>`.
- Requests have timeouts, a minimum distance and a daily limit per provider. Temporary errors are retried with growing
  delays, and `Retry-After` is respected. Each provider runs on its own, so that one failure does not stop the others. A
  failing provider is tried again after 15 minutes, then less and less often.
- Unchanged listings only get a new verification date. Only new and changed jobs are embedded again.
- **Search job boards now** on the search page asks providers with a search API directly (10 times per hour and user). Only
  the search words leave the server, never anything about the user.

### Normalisation

Location, country, work mode, level, employment type, pay, skills and dates are brought into one form. **Missing values
stay missing** and are shown as "not stated". A job without a location is not assumed to be remote. When a provider only
gives the date of the last change, the interface says "Updated" instead of "Posted".

### Duplicates

A listing belongs to a known job if one of these applies, in this order:

1. the same provider and external ID
2. the same link, ignoring tracking parameters
3. the same company, title and compatible place, **and** a similar description

The third rule compares the text, so that two different vacancies with the same title stay apart. A merged job keeps a
reference to every source. If one source closes it, it stays open while another still lists it.

### Freshness

Each job has separate dates for publication, discovery and last verification. A job is hidden when

- its expiry date has passed,
- the provider says that it is closed, or it is missing from a feed that is known to be complete, or
- no source has confirmed it for `JOB_STALE_DAYS` (21).

A failed, empty or suspiciously small response never closes jobs. Hidden jobs leave search and recommendations at once and
are deleted after `JOB_RETENTION_DAYS` (30).

### Applying

"Apply" opens the link from the provider, unchanged, in a new tab. Only `http` and `https` addresses are stored and shown.
JobMatch AI never submits an application or sends your data to the employer.

### Managing sources

```bash
docker compose exec backend python -m app.cli admin you@example.com
```

This makes a registered user an administrator, who then sees **Job sources** in the menu. Rights can only be granted on
the command line. Names of missing settings are shown there, their values never.

## How matching works

1. **Index.** Each job becomes an overview passage (title, category, level, skills) and passages of about 700
   characters from its description. They are embedded and stored in FAISS.
2. **Represent the candidate.** The profile becomes passages for the overview, each experience and project bullet,
   and education. Name, email and phone are not part of it.
3. **Retrieve.** Semantic and keyword search each rank the catalogue. The two lists are fused, and the best 100 jobs
   continue.
4. **Rank.** Each remaining job gets the score described below.
5. **Explain.** The explanation is built from the comparison and from the retrieved resume and job passages.

### Hybrid retrieval

- **Semantic:** cosine similarity between candidate and job passages. A job counts with its best passage.
- **Keyword:** Okapi BM25 (`k1 = 1.5`, `b = 0.75`), which rewards exact terms such as product names.
- **Fusion:** weighted reciprocal rank fusion by default:

  `fused(job) = 0.6 / (60 + semantic rank) + 0.4 / (60 + keyword rank)`

  It uses ranks, because cosine and BM25 values are not comparable. `HYBRID_STRATEGY=weighted` uses a weighted sum of
  min-max normalised scores instead.

Natural-language search uses the same retrieval. Skills, level, employment type, location and "remote" found in the
query become filters. If nothing passes them, they are relaxed step by step, for example from a city to its country, and
the interface says so.

### Ranking formula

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
  heuristic, chosen by looking at the demo catalogue.
- Change the defaults with `RANKING_WEIGHTS`. Each user can also set personal weights in the settings.

**The score describes fit. It is not a probability of being hired**, and it has not been evaluated against hiring outcomes.

### Grounded explanations

The LLM receives the computed comparison and the retrieved passages, and must return structured output, which is
validated. Quotes that do not occur in the resume or job are removed, and so are strengths that claim a missing skill.
Timeouts and temporary errors are retried. If the provider still fails, or no key is set, a rule-based explanation is
shown and labelled as such. AI text is requested only when a user clicks the button, and it is cached.

## Database

```mermaid
erDiagram
    users ||--o| candidate_profiles : has
    candidate_profiles ||--o{ candidate_chunks : "is split into"
    users ||--o{ jobs : imports
    users ||--o{ recommendations : receives
    jobs ||--o{ recommendations : "appears in"
    jobs ||--o{ job_sources : "is listed at"
    users ||--o{ match_explanations : requests
    jobs ||--o{ match_explanations : "is explained by"

    users { int id PK
            string email UK
            string password_hash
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
            bool is_demo
            string content_hash }
    job_sources { int id PK
            int job_id FK
            string provider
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
            json match }
    match_explanations { int id PK
            int user_id FK
            int job_id FK
            string cache_key
            json explanation }
```

Jobs with an owner are visible to that user only. `provider_states` and `sync_runs` hold the schedule and the log. Migrations run when the backend starts.

## API

Interactive documentation: `/api/docs`. All paths start with `/api`. Reading and searching jobs works
without an account. The rest needs the session cookie or an `Authorization: Bearer` token, and `/admin` an administrator.

| Method and path | Purpose |
|---|---|
| `POST /auth/register`, `/auth/login`, `/auth/logout` | Create, start and end sessions |
| `GET /auth/me` | Current user |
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
| `GET /jobs/sources`, `/jobs/sync/status`, `/jobs/statistics` | Sources, last synchronisation, numbers of real jobs |
| `POST /jobs/ingest` | Import from CSV |
| `GET /admin/jobs/providers`, `PUT /admin/jobs/providers/{key}` | State of each provider; switch it on or off |
| `POST /admin/jobs/sync` | Start a synchronisation (also with `X-Sync-Token`) |
| `GET /admin/jobs/sync/logs` | Log with counts and errors |
| `POST /recommendations/generate` | Compute recommendations |
| `GET /recommendations` | List with filters, sorting and pagination |
| `GET /recommendations/{job_id}` | Match analysis of one job |
| `POST /analysis/match` | Match analysis with an AI explanation |
| `GET /analysis/skill-gaps`, `/analysis/dashboard` | Aggregated analyses |
| `GET /health` | Status, active embedding model, index size |

Errors have the form `{"detail": "...", "code": "..."}`, plus `errors` with field names for invalid input.

## Local development

Needs Python 3.11 to 3.13 and Node.js 22.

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

**Command line** (in `backend`): `python -m app.cli sync` (`--due`, `--provider remotive`), `admin EMAIL`
(`--revoke`), `seed`, `ingest jobs.csv`, `reindex`. For continuous synchronisation, run `python -m app.worker`.

### Configuration

All settings are environment variables, documented in [.env.example](.env.example). The most important:

| Variable | Default | Meaning |
|---|---|---|
| `JWT_SECRET` | random per start | Signs sessions. Required in production. |
| `DATABASE_URL` | SQLite file | PostgreSQL connection |
| `GEMINI_API_KEY` | none | Enables AI explanations |
| `LLM_PROVIDER`, `LLM_MODEL` | `google_genai`, `gemini-3.8-flash` | Any LangChain chat provider. Others need their integration package and key variable. |
| `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` | none | Enable Adzuna |
| `JOOBLE_API_KEY`, `JOOBLE_DOMAIN`, `JOOBLE_LOCATION` | none, `in.jooble.org`, `India` | Enable Jooble. The key belongs to one domain. |
| `JOB_SYNC_COUNTRIES` | `IN` | Countries to query at Himalayas and Adzuna |
| `JOB_SYNC_QUERIES` | eight technical roles | What to query at Himalayas, Adzuna and Jooble |
| `JOB_SYNC_MAX_PAGES` | 3 | Pages per query or feed |
| `JOB_STALE_DAYS`, `JOB_RETENTION_DAYS` | 21, 30 | When to hide and when to delete jobs |
| `JOB_SYNC_TOKEN` | none | Lets an external scheduler start synchronisations |
| `EMBEDDING_PROVIDER` | `sentence-transformers` | `hashing` needs no model and little memory, but only matches words |
| `MIN_RECOMMENDATION_SCORE` | 50 | Jobs with a lower score are not recommended |
| `BACKEND_URL` | `http://localhost:8000` | Where the frontend forwards `/api`. **Read at build time.** |

## Tests

```bash
# backend
pytest                    # everything; "-m 'not model'" skips the test that loads the real model
ruff check . && ruff format --check . && mypy app

# frontend
npm test
npm run lint && npm run typecheck && npm run build
npm run e2e               # needs the running application; first: npx playwright install chromium
```

Set `TEST_DATABASE_URL` to an **empty, disposable** PostgreSQL database to run the integration tests there. They delete its
contents. The tests cover missing and damaged files, empty catalogues, missing keys, and database and LLM failures.
CI runs everything, including the browser tests against the Docker setup.

No test contacts a job board. To check the real APIs, with one small request each:

```bash
LIVE_PROVIDER_TESTS=1 pytest tests/live
```

## Deployment

These are instructions; no public instance is maintained.

**Backend on Render.** Create a Blueprint from this repository. [render.yaml](render.yaml) defines the API, a PostgreSQL
database, a cron job for the synchronisation and a disk for resumes and the index, on paid plans. Enter `CORS_ORIGINS` (your frontend URL) and optionally
`GEMINI_API_KEY` and the job board credentials.

**Backend on Railway.** Create a service with the root directory `backend`; the Dockerfile is detected. Add a PostgreSQL
database and a volume at `/data`. Set `DATABASE_URL`, `ENVIRONMENT=production`, `COOKIE_SECURE=true`, `JWT_SECRET` and
`CORS_ORIGINS`. Add a second service from the same directory with the start command `python -m app.worker` and the same
variables.

**Frontend on Vercel.** Import the repository with the root directory `frontend` and set `BACKEND_URL` to the public URL
of the backend. Redeploy after changing it.

Run one backend instance with one worker, because the vector index and the login limiter live in its memory.

## Known limitations

- Resume parsing uses rules for English resumes with common section headings. Scanned PDFs are rejected with an
  explanation, since there is no OCR. Unusual layouts need manual correction.
- Skills are recognised from a built-in list focused on technology and data jobs. Other skills can be entered by
  hand and match only by name.
- The default embedding model is made for English.
- Ranking weights and similarity ranges are reasoned defaults. There is no labelled data set, so no accuracy figures are given.
- The index is exact and in memory, for one process. This suits thousands of jobs, not millions.
- Emails are not verified, and there is no password reset.
- Without Adzuna or Jooble, most jobs are in Europe or remote. On-site jobs in India need one of the two.
- Live search covers Himalayas only until Adzuna or Jooble is configured.
- Himalayas asks for a free Himalayas account before you can apply there.
- Jobicy and some other sources only publish recent listings, so older vacancies are missing.
- Country, level and skills are read from text by rules when a provider does not state them, and can be wrong.
- The provider terms were read in December 2026 and may change.

## Possible improvements

- Learn ranking weights from user feedback, and evaluate them on labelled matches
- Multilingual embeddings and OCR
- `pgvector` for several backend instances, and background jobs for large imports
- Password reset, email verification and notifications about new matching jobs
