from fastapi import APIRouter, Depends, Body
from sqlalchemy.orm import Session
from backend.app.database import get_db
from backend.app.schemas.schemas import NovaChatRequest, NovaChatResponse
from backend.app.ai.nova_service import NovaService

router = APIRouter(prefix="/ai", tags=["Nova AI Copilot"])

@router.post("/chat", response_model=NovaChatResponse)
def nova_chat(req: NovaChatRequest, db: Session = Depends(get_db)):
    result = NovaService.generate_chat_response(
        context_page=req.context_page,
        entity_id=req.entity_id,
        prompt_action=req.prompt_action,
        custom_message=req.custom_message,
        db=db
    )
    return NovaChatResponse(**result)

@router.post("/outreach", response_model=NovaChatResponse)
def generate_outreach_endpoint(req: NovaChatRequest, db: Session = Depends(get_db)):
    result = NovaService.generate_chat_response(
        context_page="relationships",
        entity_id=req.entity_id,
        prompt_action=req.prompt_action,
        custom_message=req.custom_message,
        db=db
    )
    return NovaChatResponse(**result)

@router.post("/company", response_model=NovaChatResponse)
def company_ai_endpoint(req: NovaChatRequest, db: Session = Depends(get_db)):
    result = NovaService.generate_chat_response(
        context_page="accounts",
        entity_id=req.entity_id,
        prompt_action=req.prompt_action,
        custom_message=req.custom_message,
        db=db
    )
    return NovaChatResponse(**result)

@router.post("/report-analysis", response_model=NovaChatResponse)
def report_analysis_endpoint(db: Session = Depends(get_db)):
    result = NovaService.generate_chat_response(
        context_page="reports",
        entity_id=None,
        prompt_action="analysis",
        custom_message=None,
        db=db
    )
    return NovaChatResponse(**result)
