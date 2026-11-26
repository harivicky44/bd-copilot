"""Deterministic fixtures for the browser test suite.

The E2E server runs this only against a temporary SQLite database created by
the test harness. Nothing here is loaded by the product application.
"""

import json
from datetime import timedelta

from sqlalchemy.orm import Session

from backend.app.auth.passwords import hash_password
from backend.app.models.models import (
    Activity,
    AuditEvent,
    Company,
    Goal,
    Lead,
    Opportunity,
    Setting,
    Signal,
    Task,
    User,
    Workspace,
    WorkspaceMembership,
    utcnow,
)

PASSWORD = "E2E!Passw0rd2026"


def _user(db: Session, name: str, email: str, password_hash: str, *, active: bool = True) -> User:
    user = User(
        name=name,
        email=email,
        designation="E2E Test User",
        timezone="UTC",
        password_hash=password_hash,
        email_verified_at=utcnow(),
        is_active=active,
    )
    db.add(user)
    db.flush()
    return user


def _workspace(db: Session, name: str, slug: str, owner: User) -> Workspace:
    workspace = Workspace(
        name=name,
        slug=slug,
        owner_user_id=owner.id,
        is_demo=False,
        is_active=True,
    )
    db.add(workspace)
    db.flush()
    return workspace


def _membership(db: Session, workspace: Workspace, user: User, role: str, status: str = "active"):
    membership = WorkspaceMembership(
        workspace_id=workspace.id,
        user_id=user.id,
        role=role,
        status=status,
        joined_at=utcnow(),
    )
    db.add(membership)
    db.flush()
    return membership


def _company(db: Session, workspace: Workspace, owner: User, **kwargs) -> Company:
    company = Company(
        workspace_id=workspace.id,
        owner_id=owner.id,
        created_by_user_id=owner.id,
        **kwargs,
    )
    db.add(company)
    db.flush()
    return company


def _lead(db: Session, workspace: Workspace, company: Company, owner: User, **kwargs) -> Lead:
    lead = Lead(
        workspace_id=workspace.id,
        company_id=company.id,
        owner_id=owner.id,
        created_by_user_id=owner.id,
        **kwargs,
    )
    db.add(lead)
    db.flush()
    return lead


def _activity(db: Session, workspace: Workspace, company: Company, actor: User, **kwargs) -> Activity:
    activity = Activity(
        workspace_id=workspace.id,
        company_id=company.id,
        created_by_user_id=actor.id,
        created_by=actor.name,
        **kwargs,
    )
    db.add(activity)
    db.flush()
    return activity


def _task(db: Session, workspace: Workspace, actor: User, **kwargs) -> Task:
    task = Task(
        workspace_id=workspace.id,
        owner_id=actor.id,
        created_by_user_id=actor.id,
        **kwargs,
    )
    db.add(task)
    db.flush()
    return task


def _opportunity(db: Session, workspace: Workspace, company: Company, actor: User, **kwargs) -> Opportunity:
    opportunity = Opportunity(
        workspace_id=workspace.id,
        company_id=company.id,
        owner_id=actor.id,
        created_by_user_id=actor.id,
        **kwargs,
    )
    db.add(opportunity)
    db.flush()
    return opportunity


def _goal(db: Session, workspace: Workspace, actor: User, **kwargs) -> Goal:
    goal = Goal(
        workspace_id=workspace.id,
        created_by_user_id=actor.id,
        **kwargs,
    )
    db.add(goal)
    db.flush()
    return goal


def _signal(db: Session, workspace: Workspace, company: Company, actor: User, **kwargs) -> Signal:
    signal = Signal(
        workspace_id=workspace.id,
        company_id=company.id,
        created_by_user_id=actor.id,
        **kwargs,
    )
    db.add(signal)
    db.flush()
    return signal


def _setting(db: Session, workspace: Workspace, actor: User, key: str, value, category: str = "General"):
    db.add(
        Setting(
            workspace_id=workspace.id,
            key=key,
            value_json=json.dumps(value),
            category=category,
            updated_by_user_id=actor.id,
        )
    )


def _audit(db: Session, workspace: Workspace, actor: User, action: str, entity_type: str, entity_id: int, metadata=None):
    db.add(
        AuditEvent(
            workspace_id=workspace.id,
            actor_user_id=actor.id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            metadata_json=json.dumps(metadata or {}),
        )
    )


def seed_fixtures(db: Session) -> None:
    now = utcnow()
    shared_hash = hash_password(PASSWORD)

    owner = _user(db, "Olivia Owner", "owner@e2e.test", shared_hash)
    admin = _user(db, "Avery Admin", "admin@e2e.test", shared_hash)
    manager = _user(db, "Morgan Manager", "manager@e2e.test", shared_hash)
    member = _user(db, "Max Member", "member@e2e.test", shared_hash)
    viewer = _user(db, "Vera Viewer", "viewer@e2e.test", shared_hash)
    beta_owner = _user(db, "Bea Beta", "beta-owner@e2e.test", shared_hash)
    beta_member = _user(db, "Ben Beta", "beta-member@e2e.test", shared_hash)
    beta_viewer = _user(db, "Val Beta", "beta-viewer@e2e.test", shared_hash)
    existing_invitee = _user(db, "Evan Existing", "existing-invitee@e2e.test", shared_hash)
    temp_manage = _user(db, "Tara Temp", "temp-manage@e2e.test", shared_hash)
    remove_me = _user(db, "Remy Remove", "remove-me@e2e.test", shared_hash)
    _user(db, "Ian Inactive", "inactive@e2e.test", shared_hash, active=False)

    alpha = _workspace(db, "1F Alpha Studio", "1f-alpha-studio", owner)
    beta = _workspace(db, "1F Beta Studio", "1f-beta-studio", beta_owner)
    empty = _workspace(db, "1F Empty Studio", "1f-empty-studio", owner)
    gamma = _workspace(db, "1F Transfer Studio", "1f-transfer-studio", beta_owner)

    _membership(db, alpha, owner, "Owner")
    _membership(db, alpha, admin, "Admin")
    _membership(db, alpha, manager, "Manager")
    _membership(db, alpha, member, "Member")
    _membership(db, alpha, viewer, "Viewer")
    _membership(db, alpha, temp_manage, "Member")
    _membership(db, alpha, remove_me, "Member")
    _membership(db, beta, beta_owner, "Owner")
    _membership(db, beta, owner, "Admin")
    _membership(db, beta, beta_member, "Member")
    _membership(db, beta, beta_viewer, "Viewer")
    _membership(db, beta, existing_invitee, "Viewer")
    _membership(db, empty, owner, "Owner")
    _membership(db, gamma, beta_owner, "Owner")
    _membership(db, gamma, beta_member, "Member")

    harbour = _company(
        db,
        alpha,
        owner,
        company_code="AFH",
        company_name="1F Alpha Harbour",
        website="https://alpha-harbour.e2e.test",
        linkedin_url="https://www.linkedin.com/company/alpha-harbour-e2e",
        country="United Kingdom",
        city="London",
        industry="Commercial Production",
        priority="High",
        relationship_status="Active",
        account_health_score=88,
        company_description="Deterministic Alpha workspace account.",
    )
    northlight = _company(
        db,
        alpha,
        owner,
        company_code="AFN",
        company_name="1F Alpha Northlight",
        website="https://alpha-northlight.e2e.test",
        country="Canada",
        city="Toronto",
        industry="Animation",
        priority="Medium",
        relationship_status="Prospect",
        account_health_score=72,
        company_description="Second deterministic Alpha workspace account.",
    )
    beacon = _company(
        db,
        alpha,
        owner,
        company_code="AFB",
        company_name="1F Alpha Beacon",
        website="https://alpha-beacon.e2e.test",
        country="United States",
        city="New York",
        industry="Advertising",
        priority="Low",
        relationship_status="Nurturing",
        account_health_score=55,
        company_description="Third deterministic Alpha workspace account.",
    )
    beta_harbour = _company(
        db,
        beta,
        beta_owner,
        company_code="BFH",
        company_name="1F Beta Harbour",
        website="https://beta-harbour.e2e.test",
        country="Canada",
        city="Vancouver",
        industry="Commercial Production",
        priority="High",
        relationship_status="Active",
        account_health_score=81,
        company_description="Deterministic Beta workspace account.",
    )
    beta_northlight = _company(
        db,
        beta,
        beta_owner,
        company_code="BFN",
        company_name="1F Beta Northlight",
        website="https://beta-northlight.e2e.test",
        country="United States",
        city="Los Angeles",
        industry="Animation",
        priority="Medium",
        relationship_status="Prospect",
        account_health_score=64,
        company_description="Second deterministic Beta workspace account.",
    )

    alice = _lead(
        db,
        alpha,
        harbour,
        owner,
        first_name="Alice",
        last_name="Alpha",
        full_name="Alice Alpha",
        designation="Executive Producer",
        department="Production",
        email="alice.alpha@e2e.test",
        phone="+44 20 7000 0001",
        linkedin_url="https://www.linkedin.com/in/alice-alpha-e2e",
        location="London, UK",
        relationship_stage="In Conversation",
        priority="High",
        notes="Alpha discovery notes for browser verification.",
        last_activity_at=now - timedelta(days=1),
    )
    adam = _lead(
        db,
        alpha,
        northlight,
        member,
        first_name="Adam",
        last_name="Alpha",
        full_name="Adam Alpha",
        designation="Head of Production",
        department="Production",
        email="adam.alpha@e2e.test",
        location="Toronto, Canada",
        relationship_stage="Follow-up",
        priority="Medium",
        notes="Owned by the Member fixture.",
        last_activity_at=now - timedelta(days=3),
    )
    ava = _lead(
        db,
        alpha,
        harbour,
        admin,
        first_name="Ava",
        last_name="Alpha",
        full_name="Ava Alpha",
        designation="VFX Producer",
        department="VFX",
        email="ava.alpha@e2e.test",
        location="London, UK",
        relationship_stage="Connected",
        priority="High",
    )
    axel = _lead(
        db,
        alpha,
        beacon,
        manager,
        first_name="Axel",
        last_name="Alpha",
        full_name="Axel Alpha",
        designation="Creative Director",
        department="Creative",
        email="axel.alpha@e2e.test",
        location="New York, USA",
        relationship_stage="Prospects",
        priority="Low",
    )
    bella = _lead(
        db,
        beta,
        beta_harbour,
        beta_owner,
        first_name="Bella",
        last_name="Beta",
        full_name="Bella Beta",
        designation="Executive Producer",
        department="Production",
        email="bella.beta@e2e.test",
        location="Vancouver, Canada",
        relationship_stage="In Conversation",
        priority="High",
        notes="Beta workspace only.",
    )
    byron = _lead(
        db,
        beta,
        beta_northlight,
        beta_owner,
        first_name="Byron",
        last_name="Beta",
        full_name="Byron Beta",
        designation="Head of Production",
        department="Production",
        email="byron.beta@e2e.test",
        location="Los Angeles, USA",
        relationship_stage="Follow-up",
        priority="Medium",
    )

    _activity(
        db,
        alpha,
        harbour,
        owner,
        lead_id=alice.id,
        activity_type="Meeting",
        channel="Email",
        subject="Alpha intro call",
        description="Deterministic activity for the Alpha workspace.",
        activity_date=now - timedelta(days=1),
    )
    _activity(
        db,
        alpha,
        harbour,
        owner,
        lead_id=alice.id,
        activity_type="LinkedIn Reply",
        channel="LinkedIn",
        subject="Alpha reply received",
        description="The Alpha contact replied with project timing.",
        activity_date=now - timedelta(days=2),
    )
    _activity(
        db,
        alpha,
        northlight,
        member,
        lead_id=adam.id,
        activity_type="Email Sent",
        channel="Email",
        subject="Alpha rate card follow-up",
        description="Follow-up sent by the Member fixture.",
        activity_date=now - timedelta(days=3),
    )
    _activity(
        db,
        beta,
        beta_harbour,
        beta_owner,
        lead_id=bella.id,
        activity_type="Meeting",
        channel="Email",
        subject="Beta discovery call",
        description="Deterministic activity for the Beta workspace.",
        activity_date=now - timedelta(days=2),
    )

    _task(
        db,
        alpha,
        owner,
        lead_id=alice.id,
        company_id=harbour.id,
        title="1F Alpha follow-up",
        description="Follow up on the Alpha proposal.",
        task_type="Follow-up",
        due_date=now - timedelta(days=1),
        priority="Urgent",
        status="Pending",
    )
    _task(
        db,
        alpha,
        owner,
        lead_id=alice.id,
        company_id=harbour.id,
        title="1F Alpha meeting preparation",
        description="Prepare the Alpha intro agenda.",
        task_type="Meeting",
        due_date=now + timedelta(days=1),
        priority="High",
        status="Pending",
    )
    _task(
        db,
        alpha,
        owner,
        lead_id=ava.id,
        company_id=harbour.id,
        title="1F Alpha proposal due",
        description="Send the Alpha commercial proposal.",
        task_type="Proposal",
        due_date=now + timedelta(days=2),
        priority="High",
        status="Pending",
    )
    _task(
        db,
        alpha,
        member,
        lead_id=adam.id,
        company_id=northlight.id,
        title="1F Alpha completed task",
        description="A completed task excluded from pending counts.",
        task_type="Follow-up",
        due_date=now - timedelta(days=5),
        priority="Low",
        status="Completed",
        completed_at=now - timedelta(days=4),
    )
    _task(
        db,
        beta,
        beta_owner,
        lead_id=bella.id,
        company_id=beta_harbour.id,
        title="1F Beta follow-up",
        description="Beta workspace follow-up.",
        task_type="Follow-up",
        due_date=now - timedelta(days=1),
        priority="High",
        status="Pending",
    )

    _opportunity(
        db,
        alpha,
        harbour,
        owner,
        lead_id=alice.id,
        opportunity_type="Commercial VFX",
        subtype="Paint & Roto / Compositing",
        title="1F Alpha commercial package",
        description="Deterministic Alpha opportunity.",
        estimated_value=25000,
        probability=70,
        stage="Proposal Sent",
        status="Active",
        fit_score=90,
    )
    _opportunity(
        db,
        alpha,
        northlight,
        manager,
        lead_id=adam.id,
        opportunity_type="AI Production",
        subtype="AI Commercial",
        title="1F Alpha AI concept",
        description="Deterministic Alpha AI opportunity.",
        estimated_value=15000,
        probability=45,
        stage="Qualification",
        status="Active",
        fit_score=78,
    )
    _opportunity(
        db,
        alpha,
        beacon,
        admin,
        lead_id=axel.id,
        opportunity_type="3D Asset Creation",
        subtype="3D Asset",
        title="1F Alpha asset package",
        description="Deterministic won opportunity.",
        estimated_value=8000,
        probability=100,
        stage="Won",
        status="Won",
        fit_score=82,
    )
    _opportunity(
        db,
        beta,
        beta_harbour,
        beta_owner,
        lead_id=bella.id,
        opportunity_type="Commercial VFX",
        title="1F Beta commercial package",
        estimated_value=18000,
        probability=55,
        stage="In Discussion",
        status="Active",
    )

    for goal_data in [
        ("monthly_revenue", "Revenue Target", 20000, 14200, "Monthly", "USD"),
        ("weekly_intro_calls", "Intro Calls", 4, 4, "Weekly", "count"),
        ("monthly_test_projects", "Test Projects", 1, 0, "Monthly", "count"),
        ("reply_rate", "Response Rate", 40, 38, "Monthly", "percent"),
        ("monthly_new_clients", "New Clients", 1, 0, "Monthly", "count"),
    ]:
        _goal(
            db,
            alpha,
            owner,
            goal_key=goal_data[0],
            title=goal_data[1],
            target_value=goal_data[2],
            current_value=goal_data[3],
            period=goal_data[4],
            unit=goal_data[5],
            is_active=True,
        )
    _goal(
        db,
        beta,
        beta_owner,
        goal_key="monthly_revenue",
        title="Revenue Target",
        target_value=30000,
        current_value=9000,
        period="Monthly",
        unit="USD",
        is_active=True,
    )

    _signal(
        db,
        alpha,
        harbour,
        owner,
        signal_type="Hiring",
        title="1F Alpha Harbour hiring compositors",
        description="Alpha Harbour posted compositor roles in the test fixture.",
        position_role="Compositor",
        openings_count=2,
        relevance_score=95,
        signal_date=now - timedelta(days=2),
    )
    _signal(
        db,
        alpha,
        northlight,
        owner,
        signal_type="New Campaign",
        title="1F Alpha Northlight campaign",
        description="Alpha Northlight announced a new campaign in the test fixture.",
        relevance_score=72,
        signal_date=now - timedelta(days=4),
    )
    _signal(
        db,
        beta,
        beta_harbour,
        beta_owner,
        signal_type="Hiring",
        title="1F Beta Harbour hiring producers",
        description="Beta Harbour posted producer roles in the test fixture.",
        position_role="Producer",
        openings_count=1,
        relevance_score=84,
        signal_date=now - timedelta(days=1),
    )

    _setting(db, alpha, owner, "target_markets", ["United Kingdom", "Canada"], "Markets")
    _setting(
        db,
        alpha,
        owner,
        "service_portfolio",
        [{"name": "Commercial VFX", "active": True}, {"name": "AI Production", "active": True}],
        "Services",
    )
    _setting(
        db,
        alpha,
        owner,
        "pipeline_stages",
        [{"key": "connected", "label": "Connected"}, {"key": "follow_up", "label": "Follow-up"}],
        "Pipeline",
    )
    _setting(
        db,
        alpha,
        owner,
        "nova_ai_preferences",
        {"tone": "Executive", "provider": None},
        "NovaAI",
    )
    _setting(db, beta, beta_owner, "target_markets", ["Canada"], "Markets")

    _audit(db, alpha, owner, "workspace.created", "workspace", alpha.id, {"fixture": True})
    _audit(db, alpha, owner, "membership.activated", "workspace_membership", 1, {"role": "Owner", "fixture": True})
    _audit(db, beta, beta_owner, "workspace.created", "workspace", beta.id, {"fixture": True})

    db.commit()
