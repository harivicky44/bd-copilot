import pytest
from fastapi.testclient import TestClient
from backend.app.main import app

client = TestClient(app)

def test_health_check():
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"

def test_dashboard_api():
    response = client.get("/api/dashboard")
    assert response.status_code == 200
    data = response.json()
    assert "today_mission" in data
    assert "pipeline_snapshot" in data
    assert "business_goals" in data
    assert "action_items" in data
    assert "morning_brief" in data

def test_leads_api():
    response = client.get("/api/leads")
    assert response.status_code == 200
    leads = response.json()
    assert len(leads) > 0
    # Check lead detail
    first_lead_id = leads[0]["id"]
    detail_res = client.get(f"/api/leads/{first_lead_id}")
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert "recent_activities" in detail
    assert "company_details" in detail

def test_companies_api():
    response = client.get("/api/companies")
    assert response.status_code == 200
    companies = response.json()
    assert len(companies) > 0
    # Check company detail & editable code
    first_comp_id = companies[0]["id"]
    detail_res = client.get(f"/api/companies/{first_comp_id}")
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert "decision_makers" in detail
    assert "fit_matrix" in detail
    assert "top_opportunity_areas" in detail

def test_intelligence_api():
    response = client.get("/api/intelligence")
    assert response.status_code == 200
    data = response.json()
    assert "opportunity_radar" in data
    assert "hiring_signals" in data
    assert "smart_recommendations" in data

def test_reports_api():
    response = client.get("/api/reports")
    assert response.status_code == 200
    data = response.json()
    assert "month_overview" in data
    assert "pipeline_funnel" in data
    assert "top_regions" in data
    assert "top_services" in data

def test_nova_ai_outreach():
    payload = {
        "context_page": "relationships",
        "entity_id": 1,
        "prompt_action": "follow_up"
    }
    response = client.post("/api/ai/outreach", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "success"
    assert "content" in data
    assert len(data["content"]) > 20

def test_global_search():
    response = client.get("/api/search?q=Framestore")
    assert response.status_code == 200
    data = response.json()
    assert len(data) > 0
