"""Helpers that create realistic inputs for tests."""

import io

from docx import Document
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

RESUME_LINES = [
    "PRIYA SHARMA",
    "Data Analyst",
    "priya.sharma@example.com | +91 98765 43210",
    "SUMMARY",
    "Data analyst focused on retail reporting and customer analytics.",
    "TECHNICAL SKILLS",
    "Languages: Python, SQL",
    "Tools: Tableau, Excel, Docker, Zoho Books",
    "WORK EXPERIENCE",
    "Data Analyst, Acme Retail",
    "Jan 2023 - Dec 2024",
    "- Built Tableau dashboards used by 40 store managers every week.",
    "- Wrote SQL queries to reconcile sales data from three source systems.",
    "Analyst Intern | Beta Corp | Jun 2022 - Dec 2022",
    "- Cleaned survey data with Pandas and documented the metrics.",
    "EDUCATION",
    "B.Tech in Computer Science, Pune University, 2018 - 2022",
    "PROJECTS",
    "Churn Prediction",
    "- Trained an XGBoost model in Python to predict customer churn.",
    "CERTIFICATIONS",
    "- Google Data Analytics Certificate",
]


def make_pdf(lines: list[str] | None = None) -> bytes:
    buffer = io.BytesIO()
    page = canvas.Canvas(buffer, pagesize=A4)
    y = 800
    for line in RESUME_LINES if lines is None else lines:
        page.drawString(50, y, line)
        y -= 18
    page.showPage()
    page.save()
    return buffer.getvalue()


def make_docx(lines: list[str] | None = None, table: list[list[str]] | None = None) -> bytes:
    document = Document()
    for line in RESUME_LINES if lines is None else lines:
        document.add_paragraph(line)
    if table:
        grid = document.add_table(rows=len(table), cols=len(table[0]))
        for row, values in zip(grid.rows, table, strict=True):
            for cell, value in zip(row.cells, values, strict=True):
                cell.text = value
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def job_payload(**overrides: object) -> dict[str, object]:
    return {
        "title": "Data Analyst",
        "company": "Example Co",
        "location": "Pune, India",
        "description": "Build dashboards and write SQL queries for the retail reporting team.",
        **overrides,
    }


JOBS_CSV = """title,company,location,description,required_skills,preferred_skills,min_years,max_years,experience_level,education_requirement,employment_type
Data Analyst,Alpha Co,"Pune, India","Build Tableau dashboards and reconcile sales data with SQL for store managers.",SQL; Excel; Python,Tableau; Power BI,1,3,mid,Bachelor's degree in Statistics,full_time
Senior iOS Developer,Beta Co,"Berlin, Germany","Develop native mobile features for a personal finance app used by thousands.",Swift; iOS; Git,SwiftUI,5,9,senior,Bachelor's degree in Computer Science,full_time
Machine Learning Engineer,Gamma Co,Remote,"Train and deploy machine learning models that predict customer churn in production.",Python; Machine Learning; PyTorch; Docker,Kubernetes,2,5,mid,Bachelor's degree in Computer Science,full_time
Data Analyst Intern,Delta Co,"Bengaluru, India","Support the analytics team by cleaning survey data and documenting metrics.",SQL; Excel,Python,0,1,intern,,internship
DevOps Engineer,Epsilon Co,"London, UK","Automate builds and deployments and manage Kubernetes clusters as code.",Linux; Docker; Kubernetes; CI/CD,Terraform,2,5,mid,,contract
"""  # noqa: E501
