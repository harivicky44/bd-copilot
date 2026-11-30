def test_health_check(client):
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"


def test_dashboard_api(auth_client):
    response = auth_client.get("/api/dashboard")
    assert response.status_code == 200
    data = response.json()
    assert "today_mission" in data
    assert "pipeline_snapshot" in data
    assert "business_goals" in data
    assert "action_items" in data
    assert "morning_brief" in data


def test_leads_api(auth_client):
    response = auth_client.get("/api/leads")
    assert response.status_code == 200
    leads = response.json()
    assert len(leads) > 0
    # Check lead detail
    first_lead_id = leads[0]["id"]
    detail_res = auth_client.get(f"/api/leads/{first_lead_id}")
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert "recent_activities" in detail
    assert "company_details" in detail


def test_companies_api(auth_client):
    response = auth_client.get("/api/companies")
    assert response.status_code == 200
    companies = response.json()
    assert len(companies) > 0
    # Check company detail & editable code
    first_comp_id = companies[0]["id"]
    detail_res = auth_client.get(f"/api/companies/{first_comp_id}")
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert "decision_makers" in detail
    assert "fit_matrix" in detail
    assert "top_opportunity_areas" in detail


def test_intelligence_api(auth_client):
    response = auth_client.get("/api/intelligence")
    assert response.status_code == 200
    data = response.json()
    assert "opportunity_radar" in data
    assert "hiring_signals" in data
    assert "smart_recommendations" in data


def test_intelligence_search_api(auth_client):
    response = auth_client.get("/api/intelligence/search?q=studio")
    assert response.status_code == 200
    data = response.json()
    assert "ai_interpretation" in data
    assert "matched_companies" in data
    assert "matched_leads" in data


def test_reports_api(auth_client):
    response = auth_client.get("/api/reports")
    assert response.status_code == 200
    data = response.json()
    assert "month_overview" in data
    assert "pipeline_funnel" in data
    assert "top_regions" in data
    assert "top_services" in data


def test_nova_ai_outreach(auth_client):
    payload = {
        "context_page": "relationships",
        "entity_id": 1,
        "prompt_action": "follow_up",
    }
    response = auth_client.post("/api/ai/outreach", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "success"
    assert "content" in data
    assert len(data["content"]) > 20


def test_global_search(auth_client):
    response = auth_client.get("/api/search?q=Demo Studio Alpha")
    assert response.status_code == 200
    data = response.json()
    assert len(data) > 0


def test_settings_does_not_expose_password_material(auth_client):
    response = auth_client.get("/api/settings")
    assert response.status_code == 200
    assert "password_hash" not in response.text
    assert "hashed_password" not in response.text
