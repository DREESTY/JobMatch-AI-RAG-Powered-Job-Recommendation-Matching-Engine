"""Generate data/demo_jobs.csv: SYNTHETIC job postings for demonstration.

Every company is invented and no record is a real vacancy. The output is
deterministic. Run from `backend/`:  python -m scripts.generate_demo_jobs
"""

import csv
import random
from pathlib import Path

OUTPUT = Path(__file__).resolve().parents[1] / "data" / "demo_jobs.csv"

COMPANIES = [
    "Northwind Labs (Demo)", "Bluepeak Systems (Demo)", "Quillon Analytics (Demo)",
    "Harborline Tech (Demo)", "Verdant Cloud (Demo)", "Saffron Digital (Demo)",
    "Lumenforge (Demo)", "Trellis Health (Demo)", "Copperleaf Finance (Demo)",
    "Orbitly (Demo)", "Mistral Bay Retail (Demo)", "Pinecrest Mobility (Demo)",
    "Kaveri Softworks (Demo)", "Stonebridge AI (Demo)", "Fableworks Studio (Demo)",
]  # fmt: skip
LOCATIONS = [
    "Bengaluru, India", "Hyderabad, India", "Pune, India", "Mumbai, India", "Delhi NCR, India",
    "Chennai, India", "London, UK", "Berlin, Germany", "New York, USA", "Austin, USA",
    "Toronto, Canada", "Singapore", "Remote", "Remote", "Remote - India",
]  # fmt: skip

LEVELS = {
    "intern": ("{} Intern", 0, 1, "internship"),
    "entry": ("Junior {}", 0, 2, "full_time"),
    "mid": ("{}", 2, 5, "full_time"),
    "senior": ("Senior {}", 5, 9, "full_time"),
    "lead": ("Lead {}", 8, 14, "full_time"),
}
LEVEL_TEXT = {
    "intern": "This is a learning-focused internship with a dedicated mentor and a real project "
    "that you will present at the end.",
    "entry": "This is an entry-level role. Internships, coursework and personal projects count, "
    "and you will be paired with an experienced colleague.",
    "mid": "You will own features from design to production and work independently day to day.",
    "senior": "You will lead the design of larger initiatives, review the work of others and "
    "mentor less experienced colleagues.",
    "lead": "You will set technical direction for the team, plan the roadmap with stakeholders "
    "and remain hands-on with the hardest problems.",
}
CS = "Bachelor's degree in Computer Science or a related field"
QUANT = "Bachelor's degree in Statistics, Mathematics, Computer Science or similar"
MASTER = "Master's degree in Computer Science, AI or a related field"

# title, category, levels, education, required skills, preferred skills, responsibilities
Role = tuple[str, str, str, str, str, str, list[str]]
ROLES: list[Role] = [
    ("Python Developer", "Software Engineering", "intern entry mid senior", CS,
     "Python; Django; SQL; Git; REST APIs", "Docker; Redis; AWS; Unit Testing",
     ["Build and maintain web services in Python that power our customer portal",
      "Design relational schemas and write efficient SQL queries",
      "Expose well-documented REST endpoints to the mobile and web teams",
      "Write automated tests and take part in code reviews",
      "Investigate production issues and improve response times"]),
    ("Backend Engineer", "Software Engineering", "entry mid senior lead", CS,
     "Python; FastAPI; PostgreSQL; Docker; REST APIs; Git", "Kubernetes; Apache Kafka; Redis; AWS",
     ["Develop asynchronous APIs that serve millions of requests per day",
      "Model data in PostgreSQL and tune slow queries",
      "Package services as containers and ship them through automated pipelines",
      "Introduce caching and message queues where they remove real bottlenecks",
      "Define service-level objectives and act on alerts"]),
    ("Java Developer", "Software Engineering", "entry mid senior", CS,
     "Java; Spring Boot; SQL; Git; OOP", "Microservices; Apache Kafka; Docker; Jenkins",
     ["Implement transaction processing services for the payments platform",
      "Break a legacy monolith into independently deployable services",
      "Integrate with banking partners through secure interfaces",
      "Write unit and integration tests for critical money flows",
      "Profile memory and thread usage under peak load"]),
    ("Frontend Developer", "Software Engineering", "intern entry mid senior", CS,
     "JavaScript; React; HTML; CSS; Git", "TypeScript; Next.js; Tailwind CSS; Web Accessibility",
     ["Turn design mock-ups into responsive, accessible interfaces",
      "Build reusable components shared by several product teams",
      "Measure and improve page load performance",
      "Work with backend developers on clear API contracts",
      "Test user interfaces across browsers and devices"]),
    ("Full Stack Developer", "Software Engineering", "entry mid senior", CS,
     "JavaScript; TypeScript; React; Node.js; MongoDB; REST APIs", "Docker; AWS; GraphQL; CI/CD",
     ["Deliver complete features across the user interface, API and database",
      "Build internal tools that save our operations team hours each week",
      "Implement authentication, permissions and audit trails",
      "Automate builds and deployments",
      "Talk to users to understand what to build next"]),
    ("Go Engineer", "Software Engineering", "mid senior", CS,
     "Go; gRPC; PostgreSQL; Docker; Microservices", "Kubernetes; Observability; Redis",
     ["Write low-latency network services for our logistics platform",
      "Design protocol buffers and versioned interfaces between teams",
      "Improve tracing, metrics and logs so incidents are resolved quickly",
      "Run capacity tests and remove concurrency bottlenecks"]),
    ("C++ Systems Engineer", "Software Engineering", "mid senior", CS,
     "C++; Linux; Data Structures; Git", "Python; Networking; Rust",
     ["Develop performance-critical components for an embedded vision product",
      "Optimise memory layout and multithreaded code",
      "Debug hardware and software interaction in the lab",
      "Maintain cross-platform build tooling"]),
    (".NET Developer", "Software Engineering", "entry mid senior", CS,
     "C#; ASP.NET; SQL Server; REST APIs", "Azure; Angular; Unit Testing",
     ["Extend the claims management system used by insurance teams",
      "Write stored procedures and reporting queries",
      "Migrate on-premise applications to the cloud",
      "Support users during quarterly releases"]),
    ("Data Scientist", "Data Science", "intern entry mid senior lead", QUANT,
     "Python; Machine Learning; Statistics; SQL; Pandas; Scikit-learn",
     "A/B Testing; XGBoost; Data Visualization; AWS",
     ["Frame business questions as measurable modelling problems",
      "Build churn, demand and pricing models and explain their limits",
      "Design controlled experiments and interpret the results",
      "Explore large customer datasets to find patterns worth acting on",
      "Present findings to non-technical decision makers"]),
    ("Forecasting Data Scientist", "Data Science", "mid senior", QUANT,
     "Python; Time Series; Statistics; Pandas; SQL", "Deep Learning; Apache Spark; MLflow",
     ["Forecast inventory demand for thousands of products",
      "Quantify uncertainty so planners can choose safe stock levels",
      "Backtest models against seasonal and promotional effects",
      "Automate retraining and monitor forecast drift"]),
    ("Machine Learning Engineer", "AI & Machine Learning", "intern entry mid senior lead", CS,
     "Python; Machine Learning; PyTorch; Docker; SQL",
     "MLOps; Kubernetes; Apache Spark; Model Deployment",
     ["Take models from notebooks to reliable production services",
      "Build training pipelines with versioned data and reproducible runs",
      "Reduce inference latency and cost",
      "Monitor model quality and detect data drift",
      "Collaborate with data scientists on feature design"]),
    ("NLP Engineer", "AI & Machine Learning", "entry mid senior", MASTER,
     "Python; NLP; Transformers; PyTorch; Hugging Face", "LLMs; spaCy; Semantic Search; Docker",
     ["Train and evaluate text classification and entity extraction models",
      "Build multilingual search over support tickets and documents",
      "Curate annotation guidelines and high-quality evaluation sets",
      "Fine-tune language models for domain-specific vocabulary"]),
    ("Generative AI Engineer", "AI & Machine Learning", "entry mid senior", CS,
     "Python; LLMs; RAG; LangChain; Vector Databases",
     "FastAPI; Prompt Engineering; AWS; Semantic Search",
     ["Build assistants that answer questions from company documents with citations",
      "Design chunking, embedding and hybrid retrieval strategies",
      "Create automated evaluations for factuality and safety",
      "Control token cost and latency in production",
      "Prototype agent workflows with internal users"]),
    ("Computer Vision Engineer", "AI & Machine Learning", "intern mid senior", MASTER,
     "Python; Computer Vision; Deep Learning; PyTorch; OpenCV", "C++; Model Deployment; Docker",
     ["Develop defect detection models for factory cameras",
      "Label, augment and balance image datasets",
      "Deploy optimised networks to edge devices",
      "Analyse failure cases together with production engineers"]),
    ("MLOps Engineer", "AI & Machine Learning", "mid senior", CS,
     "Python; MLOps; Docker; Kubernetes; CI/CD", "MLflow; Terraform; AWS; Apache Airflow",
     ["Provide a self-service platform for training and deploying models",
      "Automate model validation, rollout and rollback",
      "Track experiments, features and model lineage",
      "Keep GPU usage and cloud spending under control"]),
    ("Data Analyst", "Analytics", "intern entry mid senior", QUANT,
     "SQL; Excel; Python; Data Visualization", "Tableau; Power BI; Statistics",
     ["Answer questions from sales and operations with clear analyses",
      "Build dashboards that teams check every morning",
      "Clean and reconcile data from several source systems",
      "Define metrics and document how they are calculated",
      "Spot unusual trends and explain what caused them"]),
    ("Business Intelligence Analyst", "Analytics", "entry mid senior", QUANT,
     "SQL; Power BI; Data Modeling; Excel", "DAX; Data Warehousing; Azure",
     ["Develop reporting models for finance and supply chain",
      "Replace manual spreadsheets with governed self-service reports",
      "Train business users to explore data on their own",
      "Improve refresh times and data freshness"]),
    ("Product Analyst", "Analytics", "entry mid", QUANT,
     "SQL; A/B Testing; Product Analytics; Statistics", "Python; Looker; Stakeholder Management",
     ["Measure how new features change user behaviour",
      "Design experiments with product managers and engineers",
      "Analyse funnels, retention and cohort trends",
      "Recommend what to build, change or stop"]),
    ("Marketing Analyst", "Analytics", "intern entry mid", QUANT,
     "Excel; Google Analytics; SQL; Data Analysis", "Tableau; A/B Testing; Python",
     ["Track campaign performance across channels",
      "Attribute sign-ups and revenue to marketing spend",
      "Segment customers for targeted campaigns",
      "Prepare weekly performance reviews"]),
    ("Data Engineer", "Data Engineering", "entry mid senior lead", CS,
     "Python; SQL; Apache Spark; ETL; Apache Airflow", "Apache Kafka; Snowflake; dbt; AWS",
     ["Build batch and streaming pipelines that feed analytics and models",
      "Design warehouse schemas for reliable reporting",
      "Add tests and alerts so bad data is caught early",
      "Tune distributed jobs to finish faster and cost less",
      "Document datasets so others can find and trust them"]),
    ("Analytics Engineer", "Data Engineering", "mid senior", QUANT,
     "SQL; dbt; Data Modeling; Snowflake; Git", "Python; Looker; Apache Airflow",
     ["Transform raw tables into tested, documented data models",
      "Create a shared semantic layer for company metrics",
      "Review analytics code and teach good practices to analysts",
      "Reduce duplicate logic between dashboards"]),
    ("Database Administrator", "Data Engineering", "mid senior", CS,
     "PostgreSQL; MySQL; Linux; Bash", "AWS; Ansible; Database Design",
     ["Keep production databases available, patched and backed up",
      "Plan replication, failover and disaster recovery drills",
      "Tune indexes and review expensive queries",
      "Automate routine maintenance"]),
    ("DevOps Engineer", "Cloud & DevOps", "entry mid senior lead", CS,
     "Linux; Docker; Kubernetes; CI/CD; AWS", "Terraform; Prometheus; Python; Ansible",
     ["Automate builds, tests and deployments for thirty services",
      "Manage clusters and cloud resources as code",
      "Improve monitoring so problems are found before customers notice",
      "Take part in a fair on-call rotation and lead blameless reviews",
      "Harden infrastructure and manage secrets"]),
    ("Cloud Engineer", "Cloud & DevOps", "entry mid senior", CS,
     "Azure; Infrastructure as Code; Networking; Linux", "Terraform; Kubernetes; PowerShell",
     ["Design landing zones, networks and access policies",
      "Migrate workloads from data centres to the cloud",
      "Control cost through right-sizing and automation",
      "Support application teams with reference architectures"]),
    ("Site Reliability Engineer", "Cloud & DevOps", "mid senior", CS,
     "Linux; Kubernetes; Python; Observability; SRE", "Go; Prometheus; Grafana; Terraform",
     ["Define reliability targets with product teams",
      "Automate away repetitive operational work",
      "Run game days and capacity planning",
      "Lead incident response and follow-up improvements"]),
    ("Android Developer", "Mobile", "entry mid senior", CS,
     "Kotlin; Android; REST APIs; Git", "Jetpack Compose; Firebase; Unit Testing",
     ["Build new screens and offline support for our delivery app",
      "Reduce crashes and battery usage",
      "Publish staged releases and monitor their health",
      "Work with designers on smooth interactions"]),
    ("iOS Developer", "Mobile", "mid senior", CS,
     "Swift; iOS; REST APIs; Git", "SwiftUI; CI/CD; Unit Testing",
     ["Develop features for a personal finance app",
      "Protect sensitive data with platform security features",
      "Modernise older screens step by step",
      "Improve accessibility for all users"]),
    ("Flutter Developer", "Mobile", "intern entry mid", CS,
     "Flutter; Dart; Firebase; Git", "REST APIs; Android; iOS",
     ["Ship one code base to both major mobile platforms",
      "Create animations and custom widgets",
      "Integrate payments, maps and push notifications",
      "Fix device-specific issues reported by users"]),
    ("QA Automation Engineer", "Quality Assurance", "entry mid senior", CS,
     "Test Automation; Selenium; Java; API Testing", "Cypress; Jenkins; Performance Testing",
     ["Design automated regression suites for web and API layers",
      "Run tests in the delivery pipeline and keep them stable",
      "Track quality metrics and release risks",
      "Coach developers on testable design"]),
    ("QA Tester", "Quality Assurance", "intern entry", CS,
     "Manual Testing; Jira; API Testing", "SQL; Selenium; Postman",
     ["Write and execute test cases for each release",
      "Report defects with clear steps to reproduce",
      "Verify fixes and explore edge cases",
      "Represent the user in planning meetings"]),
    ("Security Analyst", "Security", "entry mid", CS,
     "Cybersecurity; SIEM; Incident Response; Networking", "Python; Vulnerability Management; Linux",
     ["Monitor alerts and investigate suspicious activity",
      "Tune detection rules to reduce noise",
      "Coordinate response to security incidents",
      "Run phishing awareness exercises"]),
    ("Application Security Engineer", "Security", "mid senior", CS,
     "OWASP; Penetration Testing; Threat Modeling; Python", "CI/CD; Cryptography; AWS",
     ["Review designs and code for security weaknesses",
      "Add automated security checks to delivery pipelines",
      "Test applications the way an attacker would",
      "Help teams fix vulnerabilities at the root"]),
    ("Product Manager", "Product & Management", "entry mid senior lead", "Bachelor's degree",
     "Product Management; Roadmapping; User Research; Stakeholder Management",
     "SQL; A/B Testing; Agile; Product Analytics",
     ["Discover customer problems through interviews and data",
      "Prioritise a roadmap that balances value and effort",
      "Write clear requirements with design and engineering",
      "Measure outcomes after launch and iterate",
      "Communicate decisions across the company"]),
    ("Business Analyst", "Product & Management", "intern entry mid senior", "Bachelor's degree",
     "Requirements Gathering; Business Analysis; Excel; User Stories",
     "SQL; Process Modeling; Jira; Power BI",
     ["Map current processes and find where time is lost",
      "Translate stakeholder needs into user stories",
      "Support acceptance testing and rollout",
      "Quantify the benefit of proposed changes"]),
    ("UX Designer", "Design", "intern entry mid senior", "",
     "Figma; User Research; Wireframing; Prototyping", "Design Systems; Web Accessibility; HTML",
     ["Plan and run usability tests",
      "Turn research into flows, wireframes and prototypes",
      "Maintain a consistent component library",
      "Work alongside developers until the details are right"]),
    ("Technical Writer", "Other", "entry mid", "",
     "Technical Writing; Git; REST APIs", "Python; HTML; User Research",
     ["Write tutorials and API references for developers",
      "Interview engineers and test instructions yourself",
      "Organise documentation so that answers are easy to find",
      "Measure what readers struggle with and improve it"]),
]  # fmt: skip


def describe(company: str, title: str, role: Role, level: str, rng: random.Random) -> str:
    _, category, _, education, required, preferred, duties = role
    _, low, high, _ = LEVELS[level]
    sample = rng.sample(duties, k=min(4, len(duties)))
    chosen = [duty for duty in duties if duty in sample]
    years = f"{low}-{high} years" if level != "intern" else "No prior professional"
    lines = [
        f"{company} is hiring a {title} for its {category.lower()} team. {LEVEL_TEXT[level]}",
        "",
        "What you will do:",
        *(f"- {duty}" for duty in chosen),
        "",
        "Requirements:",
        f"- {years} {'of relevant ' if level != 'intern' else ''}experience"
        f"{' is needed' if level == 'intern' else ''}",
        f"- Working knowledge of {required.replace(';', ',')}",
        *([f"- {education}"] if education else []),
        "",
        "Nice to have:",
        f"- {preferred.replace(';', ',')}",
    ]
    return "\n".join(lines)


def generate() -> list[dict[str, str]]:
    rng = random.Random(20260101)
    rows = []
    for role in ROLES:
        name, category, levels, education, required, preferred, _ = role
        for level in levels.split():
            pattern, low, high, employment = LEVELS[level]
            title = pattern.format(name)
            company, location = rng.choice(COMPANIES), rng.choice(LOCATIONS)
            if employment == "full_time" and rng.random() < 0.15:
                employment = rng.choice(["contract", "part_time"])
            rows.append(
                {
                    "title": title,
                    "company": company,
                    "location": location,
                    "description": describe(company, title, role, level, rng),
                    "required_skills": required,
                    "preferred_skills": preferred,
                    "min_years": str(low),
                    "max_years": str(high),
                    "experience_level": level,
                    "education_requirement": education,
                    "employment_type": employment,
                    "category": category,
                }
            )
    return rows


def main() -> None:
    rows = generate()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} synthetic jobs to {OUTPUT}")


if __name__ == "__main__":
    main()
