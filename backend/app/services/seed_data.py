import json
import datetime
from sqlalchemy.orm import Session
from backend.app.models.models import (
    User, Workspace, WorkspaceMembership,
    Company, Lead, Activity, Opportunity, Task, Goal, Signal, Setting
)
from backend.app.services.provenance_service import (
    SOURCE_DEMONSTRATION,
    set_provenance,
)

def seed_database(db: Session):
    # Check if database is already seeded
    if db.query(User).first():
        return

    # 1. Seed Main User
    main_user = User(
        name='Demo Owner',
        email='demo.owner@example.test',
        designation="BD Director",
        timezone="America/New_York",
        avatar='data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw=='
    )
    db.add(main_user)
    db.commit()
    db.refresh(main_user)

    # 1b. Seed Default Workspace and Owner membership
    workspace = Workspace(
        name="Default Workspace",
        slug="default",
        owner_user_id=main_user.id,
        is_demo=True,
    )
    db.add(workspace)
    db.commit()
    db.refresh(workspace)

    membership = WorkspaceMembership(
        workspace_id=workspace.id,
        user_id=main_user.id,
        role="Owner",
        status="active",
        joined_at=datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None),
    )
    db.add(membership)
    db.commit()

    # 2. Seed Companies
    companies_data = [
        {
            "company_code": 'DEMO01',
            "company_name": 'Demo Studio Alpha',
            "website": 'https://demo-studio-alpha.example.test',
            "linkedin_url": None,
            "headquarters": "London, UK",
            "country": "United Kingdom",
            "city": "London",
            "industry": "Advertising / Commercial Production",
            "company_size": "51 - 200",
            "estimated_revenue": "$20M - $50M",
            "ownership": "Private",
            "target_tier": "Tier 1",
            "priority": "High",
            "relationship_status": "Active",
            "account_health_score": 92,
            "founded_year": "2006",
            "outsourcing_model": "Project Based",
            "preferred_regions": "Europe, North America, APAC",
            "company_description": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "ai_summary": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.'
        },
        {
            "company_code": 'DEMO02',
            "company_name": 'Demo Studio Bravo',
            "website": 'https://demo-studio-bravo.example.test',
            "linkedin_url": None,
            "headquarters": "London, UK",
            "country": "United Kingdom",
            "city": "London",
            "industry": "VFX & Film Production",
            "company_size": "1000+",
            "estimated_revenue": "$100M+",
            "ownership": "Private",
            "target_tier": "Tier 1",
            "priority": "High",
            "relationship_status": "Active",
            "account_health_score": 89,
            "founded_year": "1986",
            "outsourcing_model": "Vendor / Overflow Roster",
            "preferred_regions": "UK, North America, APAC",
            "company_description": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "ai_summary": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.'
        },
        {
            "company_code": 'DEMO03',
            "company_name": 'Demo Studio Charlie',
            "website": 'https://demo-studio-charlie.example.test',
            "linkedin_url": None,
            "headquarters": "New York, USA",
            "country": "United States",
            "city": "New York",
            "industry": "Commercials & Animation",
            "company_size": "51 - 200",
            "estimated_revenue": "$25M - $50M",
            "ownership": "Private",
            "target_tier": "Tier 1",
            "priority": "Medium",
            "relationship_status": "Prospect",
            "account_health_score": 84,
            "founded_year": "2000",
            "outsourcing_model": "Project Based",
            "preferred_regions": "North America",
            "company_description": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "ai_summary": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.'
        },
        {
            "company_code": 'DEMO04',
            "company_name": 'Demo Studio Delta',
            "website": 'https://demo-studio-delta.example.test',
            "linkedin_url": None,
            "headquarters": "London, UK",
            "country": "United Kingdom",
            "city": "London",
            "industry": "Advertising & VFX",
            "company_size": "500 - 1000",
            "estimated_revenue": "$75M+",
            "ownership": "Public",
            "target_tier": "Tier 1",
            "priority": "High",
            "relationship_status": "Active",
            "account_health_score": 88,
            "founded_year": "1990",
            "outsourcing_model": "Preferred Partner",
            "preferred_regions": "Europe, North America",
            "company_description": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "ai_summary": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.'
        },
        {
            "company_code": 'DEMO05',
            "company_name": 'Demo Studio Echo',
            "website": 'https://demo-studio-echo.example.test',
            "linkedin_url": None,
            "headquarters": "London, UK",
            "country": "United Kingdom",
            "city": "London",
            "industry": "Film & Episodic VFX",
            "company_size": "5000+",
            "estimated_revenue": "$200M+",
            "ownership": "Private",
            "target_tier": "Tier 1",
            "priority": "High",
            "relationship_status": "Active",
            "account_health_score": 85,
            "founded_year": "1998",
            "outsourcing_model": "Global Capacity Partner",
            "preferred_regions": "Europe, North America, APAC",
            "company_description": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "ai_summary": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.'
        },
        {
            "company_code": 'DEMO06',
            "company_name": 'Demo Studio Foxtrot',
            "website": 'https://demo-studio-foxtrot.example.test',
            "linkedin_url": None,
            "headquarters": "San Francisco, USA",
            "country": "United States",
            "city": "San Francisco",
            "industry": "Feature Film VFX",
            "company_size": "2000+",
            "estimated_revenue": "$300M+",
            "ownership": "Subsidiary",
            "target_tier": "Tier 1",
            "priority": "High",
            "relationship_status": "Nurturing",
            "account_health_score": 91,
            "founded_year": "1975",
            "outsourcing_model": "Approved Vendor List",
            "preferred_regions": "Global",
            "company_description": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "ai_summary": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.'
        },
        {
            "company_code": 'DEMO07',
            "company_name": 'Demo Studio Golf',
            "website": 'https://demo-studio-golf.example.test',
            "linkedin_url": None,
            "headquarters": "Vancouver, Canada",
            "country": "Canada",
            "city": "Vancouver",
            "industry": "Simulation & VFX",
            "company_size": "1000+",
            "estimated_revenue": "$100M+",
            "ownership": "Subsidiary",
            "target_tier": "Tier 2",
            "priority": "Medium",
            "relationship_status": "Follow-up",
            "account_health_score": 80,
            "founded_year": "1989",
            "outsourcing_model": "Project Based",
            "preferred_regions": "North America, Europe",
            "company_description": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "ai_summary": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.'
        },
        {
            "company_code": 'DEMO08',
            "company_name": 'Demo Studio Hotel',
            "website": 'https://demo-studio-hotel.example.test',
            "linkedin_url": None,
            "headquarters": "Montreal, Canada",
            "country": "Canada",
            "city": "Montreal",
            "industry": "VFX & Advertising",
            "company_size": "800+",
            "estimated_revenue": "$60M+",
            "ownership": "Private",
            "target_tier": "Tier 2",
            "priority": "Medium",
            "relationship_status": "In Conversation",
            "account_health_score": 82,
            "founded_year": "2006",
            "outsourcing_model": "Project Based",
            "preferred_regions": "North America, Europe",
            "company_description": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "ai_summary": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.'
        }
    ]

    company_objs = {}
    for c_data in companies_data:
        comp = Company(
            **c_data,
            workspace_id=workspace.id,
            created_by_user_id=main_user.id,
            owner_id=main_user.id,
        )
        db.add(comp)
        db.commit()
        db.refresh(comp)
        company_objs[comp.company_code] = comp

    # 3. Seed Leads
    now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    leads_data = [
        {
            "company_id": company_objs['DEMO02'].id,
            "first_name": 'Demo',
            "last_name": 'Contact 01',
            "full_name": 'Demo Contact 01',
            "designation": "Executive Producer",
            "department": "Production",
            "linkedin_url": None,
            "email": 'demo.contact01@example.test',
            "phone": None,
            "location": "London, UK",
            "avatar": None,
            "relationship_stage": "In Conversation",
            "priority": "High Priority",
            "is_starred": True,
            "owner_id": main_user.id,
            "last_activity_at": now - datetime.timedelta(days=2),
            "next_follow_up_at": now + datetime.timedelta(days=1),
            "notes": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "ai_relationship_summary": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.'
        },
        {
            "company_id": company_objs['DEMO01'].id,
            "first_name": 'Demo',
            "last_name": 'Contact 02',
            "full_name": 'Demo Contact 02',
            "designation": "CEO & Managing Partner",
            "department": "Executive",
            "linkedin_url": None,
            "email": 'demo.contact02@example.test',
            "phone": None,
            "location": "London, UK",
            "avatar": None,
            "relationship_stage": "In Conversation",
            "priority": "High Priority",
            "is_starred": True,
            "owner_id": main_user.id,
            "last_activity_at": now - datetime.timedelta(hours=1),
            "next_follow_up_at": now + datetime.timedelta(days=2),
            "notes": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "ai_relationship_summary": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.'
        },
        {
            "company_id": company_objs['DEMO04'].id,
            "first_name": 'Demo',
            "last_name": 'Contact 03',
            "full_name": 'Demo Contact 03',
            "designation": "Head of VFX",
            "department": "VFX",
            "linkedin_url": None,
            "email": 'demo.contact03@example.test',
            "phone": None,
            "location": "London, UK",
            "avatar": None,
            "relationship_stage": "Connection Pending",
            "priority": "High Priority",
            "is_starred": False,
            "owner_id": main_user.id,
            "last_activity_at": now - datetime.timedelta(hours=3),
            "next_follow_up_at": now + datetime.timedelta(days=3),
            "notes": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "ai_relationship_summary": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.'
        },
        {
            "company_id": company_objs['DEMO08'].id,
            "first_name": 'Demo',
            "last_name": 'Contact 04',
            "full_name": 'Demo Contact 04',
            "designation": "VFX Supervisor",
            "department": "Creative",
            "linkedin_url": None,
            "email": 'demo.contact04@example.test',
            "phone": None,
            "location": "Montreal, Canada",
            "avatar": None,
            "relationship_stage": "In Conversation",
            "priority": "Medium",
            "is_starred": False,
            "owner_id": main_user.id,
            "last_activity_at": now - datetime.timedelta(hours=5),
            "next_follow_up_at": now + datetime.timedelta(days=1),
            "notes": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "ai_relationship_summary": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.'
        },
        {
            "company_id": company_objs['DEMO07'].id,
            "first_name": 'Demo',
            "last_name": 'Contact 05',
            "full_name": 'Demo Contact 05',
            "designation": "CG Supervisor",
            "department": "VFX",
            "linkedin_url": None,
            "email": 'demo.contact05@example.test',
            "phone": None,
            "location": "Vancouver, Canada",
            "avatar": None,
            "relationship_stage": "Follow-up",
            "priority": "Medium",
            "is_starred": False,
            "owner_id": main_user.id,
            "last_activity_at": now - datetime.timedelta(days=1),
            "next_follow_up_at": now,
            "notes": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "ai_relationship_summary": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.'
        },
        {
            "company_id": company_objs['DEMO01'].id,
            "first_name": 'Demo',
            "last_name": 'Contact 06',
            "full_name": 'Demo Contact 06',
            "designation": "Head of Production",
            "department": "Production",
            "linkedin_url": None,
            "email": 'demo.contact06@example.test',
            "phone": None,
            "location": "London, UK",
            "avatar": None,
            "relationship_stage": "Connected",
            "priority": "High Priority",
            "is_starred": False,
            "owner_id": main_user.id,
            "last_activity_at": now - datetime.timedelta(days=4),
            "next_follow_up_at": now + datetime.timedelta(days=4),
            "notes": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "ai_relationship_summary": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.'
        },
        {
            "company_id": company_objs['DEMO01'].id,
            "first_name": 'Demo',
            "last_name": 'Contact 07',
            "full_name": 'Demo Contact 07',
            "designation": "VFX Supervisor",
            "department": "Creative",
            "linkedin_url": None,
            "email": 'demo.contact07@example.test',
            "phone": None,
            "location": "London, UK",
            "avatar": None,
            "relationship_stage": "In Conversation",
            "priority": "High Priority",
            "is_starred": False,
            "owner_id": main_user.id,
            "last_activity_at": now - datetime.timedelta(days=2),
            "next_follow_up_at": now + datetime.timedelta(days=2),
            "notes": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "ai_relationship_summary": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.'
        },
        {
            "company_id": company_objs['DEMO01'].id,
            "first_name": 'Demo',
            "last_name": 'Contact 08',
            "full_name": 'Demo Contact 08',
            "designation": "Head of Finance",
            "department": "Finance",
            "linkedin_url": None,
            "email": 'demo.contact08@example.test',
            "phone": None,
            "location": "London, UK",
            "avatar": None,
            "relationship_stage": "Connected",
            "priority": "Medium",
            "is_starred": False,
            "owner_id": main_user.id,
            "last_activity_at": now - datetime.timedelta(days=8),
            "next_follow_up_at": None,
            "notes": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "ai_relationship_summary": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.'
        },
        {
            "company_id": company_objs['DEMO03'].id,
            "first_name": 'Demo',
            "last_name": 'Contact 09',
            "full_name": 'Demo Contact 09',
            "designation": "Creative Director",
            "department": "Creative",
            "linkedin_url": None,
            "email": 'demo.contact09@example.test',
            "phone": None,
            "location": "New York, USA",
            "avatar": None,
            "relationship_stage": "Follow-up",
            "priority": "High Priority",
            "is_starred": True,
            "owner_id": main_user.id,
            "last_activity_at": now - datetime.timedelta(days=3),
            "next_follow_up_at": now,
            "notes": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "ai_relationship_summary": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.'
        },
        {
            "company_id": company_objs['DEMO05'].id,
            "first_name": 'Demo',
            "last_name": 'Contact 10',
            "full_name": 'Demo Contact 10',
            "designation": "Executive Producer - Episodic",
            "department": "Production",
            "linkedin_url": None,
            "email": 'demo.contact10@example.test',
            "phone": None,
            "location": "London, UK",
            "avatar": None,
            "relationship_stage": "In Conversation",
            "priority": "High Priority",
            "is_starred": False,
            "owner_id": main_user.id,
            "last_activity_at": now - datetime.timedelta(days=2),
            "next_follow_up_at": now + datetime.timedelta(days=2),
            "notes": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "ai_relationship_summary": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.'
        }
    ]

    lead_objs = {}
    for l_data in leads_data:
        lead = Lead(
            **l_data,
            workspace_id=workspace.id,
            created_by_user_id=main_user.id,
        )
        db.add(lead)
        db.commit()
        db.refresh(lead)
        lead_objs[lead.full_name] = lead

    # 4. Seed Chronological Activities for Demo Contact 01
    rebecca = lead_objs['Demo Contact 01']
    etc_company = company_objs['DEMO01']
    fs_company = company_objs['DEMO02']

    activities_data = [
        {
            "lead_id": rebecca.id,
            "company_id": fs_company.id,
            "activity_type": "Connection Request",
            "channel": "LinkedIn",
            "subject": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "description": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "activity_date": now - datetime.timedelta(days=12)
        },
        {
            "lead_id": rebecca.id,
            "company_id": fs_company.id,
            "activity_type": "Connection Accepted",
            "channel": "LinkedIn",
            "subject": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "description": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "activity_date": now - datetime.timedelta(days=12)
        },
        {
            "lead_id": rebecca.id,
            "company_id": fs_company.id,
            "activity_type": "File Shared",
            "channel": "LinkedIn",
            "subject": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "description": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "activity_date": now - datetime.timedelta(days=9)
        },
        {
            "lead_id": rebecca.id,
            "company_id": fs_company.id,
            "activity_type": "LinkedIn Message",
            "channel": "LinkedIn",
            "subject": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "description": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "activity_date": now - datetime.timedelta(days=9)
        },
        {
            "lead_id": rebecca.id,
            "company_id": fs_company.id,
            "activity_type": "LinkedIn Reply",
            "channel": "LinkedIn",
            "subject": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "description": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "activity_date": now - datetime.timedelta(days=2)
        },
        # ETC Activities
        {
            "lead_id": lead_objs['Demo Contact 02'].id,
            "company_id": etc_company.id,
            "activity_type": "Meeting",
            "channel": "Video",
            "subject": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "description": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "activity_date": now - datetime.timedelta(days=5)
        },
        {
            "lead_id": lead_objs['Demo Contact 06'].id,
            "company_id": etc_company.id,
            "activity_type": "Proposal",
            "channel": "Email",
            "subject": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "description": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "activity_date": now - datetime.timedelta(days=3)
        }
    ]

    for a_data in activities_data:
        act = Activity(
            **a_data,
            workspace_id=workspace.id,
            created_by_user_id=main_user.id,
        )
        db.add(act)
    db.commit()

    # 5. Seed Opportunities
    opportunities_data = [
        {
            "company_id": etc_company.id,
            "lead_id": lead_objs['Demo Contact 06'].id,
            "opportunity_type": "Commercial VFX",
            "subtype": "Paint & Roto / Compositing",
            "title": "Commercial Campaign - Q3",
            "description": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "estimated_value": 45000.0,
            "probability": 75,
            "stage": "In Discussion",
            "status": "Active",
            "fit_score": 95,
            "confidence": "High",
            "why_it_fits": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "suggested_approach": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "next_action": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "expected_close_date": now + datetime.timedelta(days=15)
        },
        {
            "company_id": etc_company.id,
            "lead_id": lead_objs['Demo Contact 02'].id,
            "opportunity_type": "3D Asset Creation",
            "subtype": "3D Asset",
            "title": "Product Launch Film",
            "description": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "estimated_value": 28000.0,
            "probability": 60,
            "stage": "Proposal Sent",
            "status": "Active",
            "fit_score": 88,
            "confidence": "High",
            "why_it_fits": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "suggested_approach": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "next_action": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "expected_close_date": now + datetime.timedelta(days=20)
        },
        {
            "company_id": etc_company.id,
            "lead_id": lead_objs['Demo Contact 07'].id,
            "opportunity_type": "AI Production",
            "subtype": "AI Commercial",
            "title": "AI Assisted Commercial",
            "description": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "estimated_value": 35000.0,
            "probability": 40,
            "stage": "Qualification",
            "status": "Active",
            "fit_score": 84,
            "confidence": "High",
            "why_it_fits": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "suggested_approach": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "next_action": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "expected_close_date": now + datetime.timedelta(days=30)
        },
        {
            "company_id": fs_company.id,
            "lead_id": rebecca.id,
            "opportunity_type": "Commercial VFX",
            "subtype": "Compositing Overflow",
            "title": "Automotive Campaign Prep & Comp",
            "description": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "estimated_value": 22000.0,
            "probability": 70,
            "stage": "In Discussion",
            "status": "Active",
            "fit_score": 92,
            "confidence": "High",
            "why_it_fits": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "suggested_approach": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "next_action": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "expected_close_date": now + datetime.timedelta(days=12)
        },
        {
            "company_id": company_objs['DEMO03'].id,
            "lead_id": lead_objs['Demo Contact 09'].id,
            "opportunity_type": "Animation",
            "subtype": "AI 2D Animation",
            "title": "Stylized Brand Anthem Short",
            "description": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "estimated_value": 18000.0,
            "probability": 50,
            "stage": "Discovery",
            "status": "Active",
            "fit_score": 78,
            "confidence": "Medium",
            "why_it_fits": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "suggested_approach": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "next_action": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "expected_close_date": now + datetime.timedelta(days=25)
        }
    ]

    for opp_data in opportunities_data:
        opp = Opportunity(
            **opp_data,
            workspace_id=workspace.id,
            created_by_user_id=main_user.id,
            owner_id=main_user.id,
        )
        db.add(opp)
    db.commit()

    # 6. Seed Tasks
    tasks_data = [
        {
            "lead_id": rebecca.id,
            "company_id": fs_company.id,
            "title": 'Follow up with Demo Contact 01 (Demo Studio Bravo)',
            "description": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "task_type": "Overdue Follow-up",
            "due_date": now,
            "priority": "High",
            "status": "Pending",
            "owner_id": main_user.id
        },
        {
            "lead_id": lead_objs['Demo Contact 05'].id,
            "company_id": company_objs['DEMO07'].id,
            "title": 'Send 3D Asset Rate Card to Demo Contact 05',
            "description": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "task_type": "Replies Awaiting Response",
            "due_date": now,
            "priority": "High",
            "status": "Pending",
            "owner_id": main_user.id
        },
        {
            "lead_id": lead_objs['Demo Contact 09'].id,
            "company_id": company_objs['DEMO03'].id,
            "title": 'Follow-up on AI Product Film demo with Demo Contact 09',
            "description": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "task_type": "Overdue Follow-up",
            "due_date": now,
            "priority": "High",
            "status": "Pending",
            "owner_id": main_user.id
        },
        {
            "lead_id": lead_objs['Demo Contact 10'].id,
            "company_id": company_objs['DEMO05'].id,
            "title": 'Prepare agenda for Demo Studio Echo intro call',
            "description": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "task_type": "Meeting to Prepare",
            "due_date": now + datetime.timedelta(days=1),
            "priority": "High",
            "status": "Pending",
            "owner_id": main_user.id
        },
        {
            "lead_id": lead_objs['Demo Contact 06'].id,
            "company_id": etc_company.id,
            "title": "Commercial Campaign Q3 Proposal Revision",
            "description": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "task_type": "Proposal Due",
            "due_date": now + datetime.timedelta(days=2),
            "priority": "Urgent",
            "status": "Pending",
            "owner_id": main_user.id
        },
        {
            "company_id": company_objs['DEMO06'].id,
            "title": "Research Demo Studio Foxtrot London commercial production roster",
            "description": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "task_type": "Account Research",
            "due_date": now + datetime.timedelta(days=3),
            "priority": "Medium",
            "status": "Pending",
            "owner_id": main_user.id
        }
    ]

    for t_data in tasks_data:
        t = Task(
            **t_data,
            workspace_id=workspace.id,
            created_by_user_id=main_user.id,
        )
        db.add(t)
    db.commit()

    # 7. Seed Goals
    goals_data = [
        {
            "goal_key": "weekly_intro_calls",
            "title": "Intro Calls",
            "target_value": 4.0,
            "current_value": 4.0,
            "period": "Weekly",
            "unit": "count",
            "is_active": True
        },
        {
            "goal_key": "monthly_test_projects",
            "title": "Test Projects",
            "target_value": 1.0,
            "current_value": 0.0,
            "period": "Monthly",
            "unit": "count",
            "is_active": True
        },
        {
            "goal_key": "monthly_revenue",
            "title": "Revenue Target",
            "target_value": 20000.0,
            "current_value": 14200.0,
            "period": "Monthly",
            "unit": "USD",
            "is_active": True
        },
        {
            "goal_key": "reply_rate",
            "title": "Response Rate",
            "target_value": 40.0,
            "current_value": 38.0,
            "period": "Monthly",
            "unit": "percent",
            "is_active": True
        },
        {
            "goal_key": "monthly_new_clients",
            "title": "New Clients",
            "target_value": 1.0,
            "current_value": 0.0,
            "period": "Monthly",
            "unit": "count",
            "is_active": True
        }
    ]

    for g_data in goals_data:
        g = Goal(
            **g_data,
            workspace_id=workspace.id,
            created_by_user_id=main_user.id,
        )
        db.add(g)
    db.commit()

    # 8. Seed Signals (Hiring, LinkedIn, Campaigns)
    signals_data = [
        {
            "company_id": fs_company.id,
            "signal_type": "Hiring",
            "title": 'Demo Studio Bravo is hiring Senior Compositor',
            "description": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "source_url": 'https://example.test/demo-source',
            "position_role": "Senior Compositor",
            "openings_count": 2,
            "relevance_score": 98,
            "signal_date": now - datetime.timedelta(days=2)
        },
        {
            "company_id": etc_company.id,
            "signal_type": "Hiring",
            "title": 'Demo Studio Alpha hiring VFX Supervisor',
            "description": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "source_url": 'https://example.test/demo-source',
            "position_role": "VFX Supervisor",
            "openings_count": 1,
            "relevance_score": 95,
            "signal_date": now - datetime.timedelta(days=3)
        },
        {
            "company_id": company_objs['DEMO03'].id,
            "signal_type": "New Project",
            "title": "New Project Announced: Nike Campaign 2025",
            "description": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "source_url": 'https://example.test/demo-source',
            "relevance_score": 92,
            "signal_date": now - datetime.timedelta(days=5)
        },
        {
            "company_id": company_objs['DEMO04'].id,
            "signal_type": "LinkedIn Activity",
            "title": "Behind the scenes from latest automotive campaign",
            "description": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "source_url": 'https://example.test/demo-source',
            "relevance_score": 88,
            "signal_date": now - datetime.timedelta(days=7)
        },
        {
            "company_id": company_objs['DEMO05'].id,
            "signal_type": "Expansion",
            "title": 'Demo Studio Echo expands episodic VFX division',
            "description": 'Demonstration record for local UI testing. No real business relationship or communication is asserted.',
            "source_url": 'https://example.test/demo-source',
            "relevance_score": 86,
            "signal_date": now - datetime.timedelta(days=4)
        }
    ]

    for s_data in signals_data:
        s = Signal(
            **s_data,
            workspace_id=workspace.id,
            created_by_user_id=main_user.id,
        )
        db.add(s)
    db.commit()

    # 9. Seed Settings
    settings_data = [
        {
            "key": "target_markets",
            "category": "Markets",
            "value_json": json.dumps(["United Kingdom", "United States", "Canada", "Australia", "United Arab Emirates"])
        },
        {
            "key": "service_portfolio",
            "category": "Services",
            "value_json": json.dumps([
                {"name": "Traditional VFX", "subtypes": ["Compositing", "Roto & Paint", "Clean-up", "Matchmove"], "active": True},
                {"name": "3D Asset Creation", "subtypes": ["2D Asset", "3D Asset", "Hard Surface", "Environments", "Characters"], "active": True},
                {"name": "AI Production", "subtypes": ["AI Commercial", "AI Product Film", "AI 2D Animation", "AI 3D Animation", "AI Hybrid Production", "AI Concept Development"], "active": True},
                {"name": "Animation", "subtypes": ["2D Cel Animation", "3D Character Animation", "Motion Graphics"], "active": True},
                {"name": "VR/XR", "subtypes": ["Virtual Production Prep", "Real-Time Unreal Assets"], "active": True}
            ])
        },
        {
            "key": "pipeline_stages",
            "category": "Pipeline",
            "value_json": json.dumps([
                {"key": "total_leads", "label": "Total Leads", "color": "#6366F1"},
                {"key": "connected", "label": "Connected", "color": "#3B82F6"},
                {"key": "in_conversation", "label": "In Conversation", "color": "#8B5CF6"},
                {"key": "follow_up", "label": "Follow-up", "color": "#F59E0B"},
                {"key": "prospects", "label": "Prospects", "color": "#10B981"},
                {"key": "future_prospects", "label": "Future Prospects", "color": "#06B6D4"},
                {"key": "connection_pending", "label": "Connection Pending", "color": "#EC4899"},
                {"key": "dnd", "label": "DND", "color": "#EF4444"},
                {"key": "no_benefit", "label": "No Benefit", "color": "#6B7280"}
            ])
        },
        {
            "key": "nova_ai_preferences",
            "category": "NovaAI",
            "value_json": json.dumps({
                "tone": "Executive & Consultative",
                "focus_services": ["Traditional VFX", "3D Asset Creation", "AI Commercial"],
                "linkedin_style": "Short, value-focused, personalized to recipient's studio work",
                "prohibit_hallucinations": True
            })
        },
        {
            "key": "integrations",
            "category": "Integrations",
            "value_json": json.dumps({
                "postgresql": {"status": "not_connected"},
                "google_sheets": {"status": "not_implemented"},
                "linkedin": {"status": "not_connected"},
            })
        }
    ]

    for st_data in settings_data:
        st = Setting(
            **st_data,
            workspace_id=workspace.id,
            updated_by_user_id=main_user.id,
        )
        db.add(st)
    db.commit()

    # 10. Mark every seeded record as demonstration data. These values are
    # sample content and must never be presented as verified CRM facts.
    for model, entity_type in (
        (Company, "company"),
        (Lead, "lead"),
        (Activity, "activity"),
        (Opportunity, "opportunity"),
        (Task, "task"),
        (Goal, "goal"),
        (Signal, "signal"),
        (Setting, "setting"),
    ):
        rows = (
            db.query(model)
            .filter(model.workspace_id == workspace.id)
            .all()
        )
        for row in rows:
            set_provenance(
                db,
                workspace_id=workspace.id,
                entity_type=entity_type,
                entity_id=row.id,
                fields=[""],
                source=SOURCE_DEMONSTRATION,
                source_detail=(
                    "Seeded demonstration record. Values are examples and were not "
                    "independently verified."
                ),
            )
    db.commit()
