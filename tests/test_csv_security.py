import csv
import io

from backend.app.services.import_service import safe_csv_cell


def test_safe_csv_cell_neutralizes_formula_prefixes():
    assert safe_csv_cell("=1+1") == "'=1+1"
    assert safe_csv_cell("+SUM(A1)") == "'+SUM(A1)"
    assert safe_csv_cell("-2+3") == "'-2+3"
    assert safe_csv_cell("@SUM(A1)") == "'@SUM(A1)"
    assert safe_csv_cell("\tcmd") == "'\tcmd"
    assert safe_csv_cell("\rcmd") == "'\rcmd"
    assert safe_csv_cell("normal text") == "normal text"
    assert safe_csv_cell(42) == 42
    assert safe_csv_cell(None) == ""


def test_csv_exports_neutralize_formula_injection(auth_client):
    import uuid

    suffix = uuid.uuid4().hex[:6]
    company_name = f"=HYPERLINK(\"https://example.test\",\"{suffix}\")"
    lead_first = f"+{suffix}"
    lead_last = f"@SUM(A1)"

    company_response = auth_client.post(
        "/api/companies",
        json={
            "company_name": company_name,
            "company_code": f"=CODE{suffix}",
            "country": "@SUM(A1)",
            "city": "-2+3",
            "website": "https://example.test",
        },
    )
    assert company_response.status_code == 200, company_response.text
    company = company_response.json()

    lead_response = auth_client.post(
        "/api/leads",
        json={
            "first_name": lead_first,
            "last_name": lead_last,
            "company_id": company["id"],
            "designation": "Executive Producer",
        },
    )
    assert lead_response.status_code == 200, lead_response.text

    companies_csv = auth_client.get("/api/import-export/export/companies")
    assert companies_csv.status_code == 200
    companies_rows = list(csv.DictReader(io.StringIO(companies_csv.text)))
    exported_company = next(row for row in companies_rows if suffix in row["company_name"])
    assert exported_company["company_name"].startswith("'=")
    assert exported_company["company_code"].startswith("'=")
    assert exported_company["country"].startswith("'@")
    assert exported_company["city"].startswith("'-")

    leads_csv = auth_client.get("/api/import-export/export/leads")
    assert leads_csv.status_code == 200
    leads_rows = list(csv.DictReader(io.StringIO(leads_csv.text)))
    exported_lead = next(row for row in leads_rows if suffix in row["first_name"])
    assert exported_lead["first_name"].startswith("'+")
    assert exported_lead["last_name"].startswith("'@")
