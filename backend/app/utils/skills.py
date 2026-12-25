"""Skill taxonomy: recognition in free text, normalisation and relationships.

The taxonomy is deliberately explicit rather than learned: every match can be
traced to a name or alias below, which keeps skill overlap explainable.
"""

import re
from collections.abc import Iterable
from functools import lru_cache

# category -> canonical name -> aliases (the canonical name always matches too)
TAXONOMY: dict[str, dict[str, list[str]]] = {
    "Programming": {
        "Python": ["python3"],
        "Java": [],
        "JavaScript": ["js", "es6", "ecmascript"],
        "TypeScript": [],
        "C": ["c language", "c programming"],
        "C++": ["cpp"],
        "C#": ["csharp", "c sharp"],
        "Go": ["golang"],
        "Rust": [],
        "Ruby": [],
        "PHP": [],
        "Swift": [],
        "Kotlin": [],
        "Scala": [],
        "R": ["r language", "r programming", "rstudio"],
        "MATLAB": [],
        "Dart": [],
        "SQL": ["structured query language"],
        "Bash": ["shell scripting", "shell script", "bash scripting"],
        "PowerShell": [],
        "HTML": ["html5"],
        "CSS": ["css3"],
        "Solidity": [],
    },
    "Web & Backend": {
        "React": ["react.js", "reactjs"],
        "Next.js": ["nextjs", "next js"],
        "Angular": ["angularjs", "angular.js"],
        "Vue.js": ["vue", "vuejs"],
        "Svelte": ["sveltekit"],
        "Redux": ["redux toolkit"],
        "Tailwind CSS": ["tailwind", "tailwindcss"],
        "Bootstrap": [],
        "Node.js": ["nodejs", "node js", "node"],
        "Express.js": ["expressjs", "express"],
        "NestJS": ["nest.js"],
        "Django": ["django rest framework", "drf"],
        "Flask": [],
        "FastAPI": ["fast api"],
        "Spring Boot": ["springboot", "spring framework", "spring"],
        "ASP.NET": ["asp.net core", ".net core", ".net", "dotnet"],
        "Ruby on Rails": ["rails"],
        "Laravel": [],
        "GraphQL": [],
        "gRPC": [],
        "REST APIs": ["rest api", "restful api", "restful apis", "restful services", "rest"],
        "Microservices": ["microservice", "microservices architecture"],
        "WebSockets": ["websocket"],
        "Web Accessibility": ["accessibility", "wcag", "a11y"],
        "Storybook": [],
        "Webpack": [],
        "Vite": [],
    },
    "Mobile": {
        "React Native": [],
        "Flutter": [],
        "Android": ["android sdk", "android development"],
        "iOS": ["ios development"],
        "SwiftUI": [],
        "Jetpack Compose": [],
    },
    "Data & Analytics": {
        "Pandas": [],
        "NumPy": [],
        "Excel": ["microsoft excel", "ms excel", "advanced excel"],
        "Tableau": [],
        "Power BI": ["powerbi"],
        "Looker": ["lookml", "looker studio"],
        "Matplotlib": [],
        "Seaborn": [],
        "Plotly": [],
        "Statistics": ["statistical analysis", "statistical modeling", "statistical modelling"],
        "A/B Testing": ["ab testing", "a/b tests", "experimentation", "split testing"],
        "Data Visualization": ["data visualisation", "dashboards", "dashboarding"],
        "Data Analysis": ["data analytics", "exploratory data analysis", "eda"],
        "Data Modeling": ["data modelling", "dimensional modeling", "dimensional modelling"],
        "Google Analytics": ["ga4"],
        "Time Series": ["time-series", "forecasting"],
        "SAS": [],
        "SPSS": [],
        "DAX": [],
    },
    "Data Engineering": {
        "Apache Spark": ["pyspark", "spark"],
        "Apache Kafka": ["kafka"],
        "Apache Airflow": ["airflow"],
        "Hadoop": ["hdfs", "mapreduce"],
        "dbt": [],
        "ETL": ["elt", "data pipelines", "data pipeline", "etl pipelines"],
        "Data Warehousing": ["data warehouse", "data warehouses"],
        "Snowflake": [],
        "BigQuery": ["google bigquery"],
        "Amazon Redshift": ["redshift"],
        "Databricks": [],
        "Apache Flink": ["flink"],
        "Data Quality": ["data validation"],
        "Hive": ["apache hive"],
    },
    "AI & Machine Learning": {
        "Machine Learning": ["ml"],
        "Deep Learning": ["neural networks"],
        "NLP": ["natural language processing"],
        "Computer Vision": [],
        "PyTorch": [],
        "TensorFlow": [],
        "Keras": [],
        "Scikit-learn": ["sklearn", "scikit learn"],
        "XGBoost": ["lightgbm", "gradient boosting"],
        "Hugging Face": ["huggingface", "hugging face transformers"],
        "Transformers": [],
        "LLMs": ["llm", "large language models", "large language model"],
        "RAG": ["retrieval-augmented generation", "retrieval augmented generation"],
        "LangChain": [],
        "LlamaIndex": [],
        "Prompt Engineering": [],
        "Vector Databases": [
            "vector database",
            "vector db",
            "faiss",
            "chromadb",
            "pinecone",
            "weaviate",
            "pgvector",
            "qdrant",
        ],
        "Generative AI": ["genai", "gen ai"],
        "Reinforcement Learning": [],
        "Recommender Systems": ["recommendation systems", "recommendation engine"],
        "MLOps": ["ml ops"],
        "MLflow": [],
        "OpenCV": [],
        "spaCy": [],
        "NLTK": [],
        "Feature Engineering": [],
        "Model Deployment": ["model serving"],
        "Semantic Search": ["embeddings", "vector search"],
        "Speech Recognition": ["asr"],
    },
    "Databases": {
        "PostgreSQL": ["postgres", "psql"],
        "MySQL": [],
        "SQL Server": ["mssql", "t-sql"],
        "Oracle Database": ["oracle db", "pl/sql"],
        "SQLite": [],
        "MongoDB": ["mongo"],
        "Redis": [],
        "Cassandra": ["apache cassandra"],
        "DynamoDB": [],
        "Elasticsearch": ["elastic search", "opensearch"],
        "Neo4j": [],
        "NoSQL": [],
        "Firebase": ["firestore"],
        "Database Design": ["schema design"],
    },
    "Cloud & DevOps": {
        "AWS": ["amazon web services", "ec2", "aws lambda", "aws s3"],
        "Azure": ["microsoft azure"],
        "Google Cloud": ["gcp", "google cloud platform"],
        "Docker": ["containerization", "containerisation"],
        "Kubernetes": ["k8s"],
        "Helm": [],
        "Terraform": [],
        "Ansible": [],
        "Jenkins": [],
        "CI/CD": [
            "ci cd",
            "continuous integration",
            "continuous delivery",
            "continuous deployment",
        ],
        "GitHub Actions": [],
        "GitLab CI": [],
        "Linux": ["unix", "ubuntu"],
        "Nginx": [],
        "Prometheus": [],
        "Grafana": [],
        "Datadog": [],
        "Observability": ["monitoring and alerting"],
        "Serverless": [],
        "Infrastructure as Code": ["iac"],
        "SRE": ["site reliability engineering"],
        "Networking": ["tcp/ip", "computer networks"],
    },
    "Security": {
        "Cybersecurity": ["information security", "infosec", "network security"],
        "Penetration Testing": ["pentesting", "ethical hacking"],
        "SIEM": ["splunk"],
        "Incident Response": [],
        "OWASP": ["owasp top 10"],
        "Threat Modeling": ["threat modelling"],
        "IAM": ["identity and access management"],
        "Vulnerability Management": ["vulnerability assessment"],
        "ISO 27001": ["soc 2"],
        "Cryptography": [],
    },
    "Engineering Practices": {
        "Git": ["github", "gitlab", "version control"],
        "Agile": ["agile methodology"],
        "Scrum": [],
        "Jira": [],
        "System Design": ["distributed systems"],
        "Data Structures": ["data structures and algorithms", "dsa", "algorithms"],
        "OOP": ["object-oriented programming", "object oriented programming"],
        "Unit Testing": ["unit tests", "pytest", "junit", "jest"],
        "Test Automation": ["automated testing", "automation testing"],
        "Selenium": [],
        "Cypress": [],
        "Playwright": [],
        "Postman": [],
        "API Testing": [],
        "Performance Testing": ["load testing", "jmeter"],
        "Manual Testing": [],
        "Code Review": ["code reviews"],
        "Technical Writing": ["technical documentation"],
    },
    "Product & Design": {
        "Product Management": [],
        "Product Strategy": [],
        "Roadmapping": ["product roadmap", "roadmaps", "product roadmaps"],
        "User Research": ["user interviews", "usability testing"],
        "Requirements Gathering": ["requirements analysis", "requirement gathering"],
        "Stakeholder Management": [],
        "Figma": [],
        "Wireframing": ["wireframes"],
        "Prototyping": ["prototypes"],
        "UI Design": ["ui/ux", "ux design", "ui/ux design"],
        "Design Systems": ["design system"],
        "Interaction Design": [],
        "Product Analytics": ["mixpanel", "amplitude"],
        "Business Analysis": [],
        "Process Modeling": ["bpmn", "process mapping"],
        "Salesforce": [],
        "SAP": [],
        "User Stories": ["user story"],
        "Project Management": [],
    },
    "Soft Skills": {
        "Communication": ["communication skills"],
        "Leadership": ["team leadership"],
        "Teamwork": ["collaboration", "team player"],
        "Problem Solving": ["problem-solving", "analytical skills"],
        "Mentoring": ["coaching"],
        "Time Management": [],
        "Critical Thinking": [],
        "Presentation": ["presentation skills", "public speaking"],
        "Adaptability": [],
        "Customer Focus": ["customer service", "customer support"],
        "Negotiation": [],
    },
}

# Names that are also ordinary English words or single letters: in free text they
# only count with this exact capitalisation.
_CASE_SENSITIVE = {
    "C", "R", "Go", "Rust", "Swift", "Dart", "Excel", "Spark", "Express", "Spring", "Rails",
    "Helm", "Hive", "Node", "REST", "SAS", "Transformers", "RAG", "React", "Presentation",
    "Bootstrap", "Vite", "Git", "IAM", "ASR", "SAP",
}  # fmt: skip

# Having the key demonstrates the values as well.
IMPLIES: dict[str, tuple[str, ...]] = {
    "PostgreSQL": ("SQL",), "MySQL": ("SQL",), "SQL Server": ("SQL",), "SQLite": ("SQL",),
    "Oracle Database": ("SQL",), "BigQuery": ("SQL",), "Snowflake": ("SQL",), "dbt": ("SQL",),
    "MongoDB": ("NoSQL",), "DynamoDB": ("NoSQL",), "Cassandra": ("NoSQL",),
    "Django": ("Python",), "Flask": ("Python",), "FastAPI": ("Python", "REST APIs"),
    "Pandas": ("Python",), "NumPy": ("Python",), "Scikit-learn": ("Python", "Machine Learning"),
    "PyTorch": ("Python", "Deep Learning"), "TensorFlow": ("Deep Learning",),
    "Keras": ("Deep Learning",), "Deep Learning": ("Machine Learning",),
    "XGBoost": ("Machine Learning",), "TypeScript": ("JavaScript",),
    "React": ("JavaScript",), "Next.js": ("React",), "Angular": ("TypeScript",),
    "Vue.js": ("JavaScript",), "Node.js": ("JavaScript",), "Express.js": ("Node.js",),
    "NestJS": ("Node.js", "TypeScript"), "Spring Boot": ("Java",), "Laravel": ("PHP",),
    "Ruby on Rails": ("Ruby",), "ASP.NET": ("C#",), "Flutter": ("Dart",),
    "SwiftUI": ("Swift", "iOS"), "Jetpack Compose": ("Kotlin", "Android"),
    "React Native": ("React",), "RAG": ("LLMs",), "LangChain": ("LLMs",),
    "LlamaIndex": ("LLMs",), "GitHub Actions": ("CI/CD",), "GitLab CI": ("CI/CD",),
    "Jenkins": ("CI/CD",), "Terraform": ("Infrastructure as Code",),
    "Tableau": ("Data Visualization",), "Power BI": ("Data Visualization",),
    "spaCy": ("NLP",), "NLTK": ("NLP",), "Scrum": ("Agile",), "OpenCV": ("Computer Vision",),
}  # fmt: skip

# Interchangeable tools: knowing one makes another quicker to learn, but is not a match.
RELATED_GROUPS: list[set[str]] = [
    {"PyTorch", "TensorFlow", "Keras"},
    {"React", "Angular", "Vue.js", "Svelte"},
    {"Django", "Flask", "FastAPI"},
    {"Express.js", "NestJS", "Spring Boot", "ASP.NET", "Ruby on Rails", "Laravel"},
    {"PostgreSQL", "MySQL", "SQL Server", "Oracle Database"},
    {"MongoDB", "DynamoDB", "Cassandra", "Firebase"},
    {"AWS", "Azure", "Google Cloud"},
    {"Tableau", "Power BI", "Looker"},
    {"Snowflake", "BigQuery", "Amazon Redshift", "Databricks"},
    {"Jenkins", "GitHub Actions", "GitLab CI"},
    {"Terraform", "Ansible"},
    {"Prometheus", "Grafana", "Datadog"},
    {"Selenium", "Cypress", "Playwright"},
    {"Java", "Kotlin", "C#", "Scala"},
    {"C", "C++", "Rust", "Go"},
    {"Swift", "Kotlin", "Dart"},
    {"React Native", "Flutter"},
    {"LangChain", "LlamaIndex"},
    {"Apache Spark", "Hadoop", "Databricks"},
    {"spaCy", "NLTK", "Hugging Face"},
    {"Matplotlib", "Seaborn", "Plotly"},
    {"R", "SAS", "SPSS"},
]

CATEGORY_OF: dict[str, str] = {
    name: category for category, skills in TAXONOMY.items() for name in skills
}

_LOOKUP: dict[str, str] = {}
for _skills in TAXONOMY.values():
    for _name, _aliases in _skills.items():
        for _term in (_name, *_aliases):
            _LOOKUP.setdefault(_term.lower(), _name)


def _pattern(terms: Iterable[str], flags: int = 0) -> re.Pattern[str]:
    # Longest first, so "React Native" wins over "React". The guards keep "C" from
    # matching inside "C++"/"C#"/"R&D" and "Node" from matching inside "Node.js".
    alternatives = "|".join(re.escape(t) for t in sorted(terms, key=len, reverse=True))
    return re.compile(rf"(?<![\w+#&])(?:{alternatives})(?![\w+#&]|\.\w|-suite)", flags)


@lru_cache(maxsize=1)
def _patterns() -> tuple[re.Pattern[str], re.Pattern[str]]:
    sensitive_lower = {term.lower() for term in _CASE_SENSITIVE}
    insensitive = [term for term in _LOOKUP if term not in sensitive_lower]
    return _pattern(insensitive, re.IGNORECASE), _pattern(_CASE_SENSITIVE)


def normalize_skill(raw: str) -> str:
    """Map an explicitly listed skill to its canonical name, or tidy unknown ones."""
    cleaned = " ".join(raw.split()).strip(" ,;•·-")
    return _LOOKUP.get(cleaned.lower(), cleaned)


def normalize_skills(raw: Iterable[str]) -> list[str]:
    """Normalise and de-duplicate case-insensitively, preserving order."""
    unique: dict[str, str] = {}
    for item in raw:
        name = normalize_skill(item)
        if name:
            unique.setdefault(name.lower(), name)
    return list(unique.values())


def extract_skills(text: str) -> list[str]:
    """Find taxonomy skills mentioned in free text, in order of first appearance."""
    first_seen: dict[str, int] = {}
    for pattern in _patterns():
        for match in pattern.finditer(text):
            name = _LOOKUP[match.group(0).lower()]
            if name == "Go" and text.startswith(" to", match.end()):  # the verb
                continue
            first_seen[name] = min(first_seen.get(name, match.start()), match.start())
    return sorted(first_seen, key=lambda name: first_seen[name])


def expand_skills(skills: Iterable[str]) -> dict[str, str]:
    """Return every skill demonstrated by ``skills``, mapped to the skill proving it."""
    proven = {skill: skill for skill in skills}
    queue = list(proven)
    while queue:
        skill = queue.pop()
        for implied in IMPLIES.get(skill, ()):
            if implied not in proven:
                proven[implied] = proven[skill]
                queue.append(implied)
    return proven


def related_skills(skill: str) -> set[str]:
    related: set[str] = set()
    for group in RELATED_GROUPS:
        if skill in group:
            related |= group
    return related - {skill}


def category_of(skill: str) -> str:
    return CATEGORY_OF.get(skill, "Other")


def group_by_category(skills: Iterable[str]) -> dict[str, list[str]]:
    grouped: dict[str, list[str]] = {}
    for skill in skills:
        grouped.setdefault(category_of(skill), []).append(skill)
    return grouped
