"""Generate the fictional resume used by the end-to-end tests.

Run from `backend/`:  python -m scripts.generate_sample_resume
"""

from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

OUTPUT = Path(__file__).resolve().parents[2] / "frontend/e2e/fixtures/sample-resume.pdf"

LINES = [
    ("title", "Asha Rao"),
    ("text", "Data Analyst"),
    ("text", "asha.rao@example.com | Pune, India"),
    ("heading", "Summary"),
    (
        "text",
        "Data analyst who turns messy retail and survey data into dashboards that teams use daily.",
    ),
    ("heading", "Skills"),
    ("text", "Languages: Python, SQL"),
    ("text", "Tools: Tableau, Excel, Pandas, Scikit-learn, Git, Docker"),
    ("heading", "Work Experience"),
    ("text", "Data Analyst, Marigold Retail (fictional)"),
    ("text", "Jan 2023 - Dec 2025"),
    ("text", "- Built Tableau dashboards that 40 store managers check every morning."),
    ("text", "- Wrote SQL queries to clean and reconcile sales data from three source systems."),
    ("text", "- Ran A/B tests on promotions and presented the results to the sales team."),
    ("text", "Data Analyst Intern, Bluebird Surveys (fictional)"),
    ("text", "Jan 2022 - Jun 2022"),
    ("text", "- Automated weekly survey reports with Python and Pandas."),
    ("heading", "Projects"),
    ("text", "Customer Churn Prediction"),
    ("text", "- Trained and evaluated a Scikit-learn model to predict which customers will leave."),
    ("heading", "Education"),
    ("text", "B.Sc in Statistics, Example University, 2019 - 2022"),
]


def main() -> None:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    page = canvas.Canvas(str(OUTPUT), pagesize=A4, invariant=1)
    y = 790
    for kind, text in LINES:
        if kind == "heading":
            y -= 8
        page.setFont(
            "Helvetica" if kind == "text" else "Helvetica-Bold", 20 if kind == "title" else 11
        )
        page.drawString(50, y, text)
        y -= 24 if kind == "title" else 17
    page.save()
    print(f"Wrote {OUTPUT}")


if __name__ == "__main__":
    main()
