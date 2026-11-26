from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.ai.nova_service import NovaService
from backend.app.auth.dependencies import RequestContext, get_current_workspace
from backend.app.database import get_db
from backend.app.schemas.schemas import NovaChatRequest, NovaChatResponse
from backend.app.services.workspace_scope import get_company_or_404, get_lead_or_404

router = APIRouter(prefix="/ai", tags=["Nova AI Copilot"])


def _validate_entity(
    db: Session,
    ctx: RequestContext,
    context_page: str,
    entity_id: int | None,
) -> None:
    if not entity_id:
        return
    if context_page == "relationships":
        get_lead_or_404(db, ctx, entity_id)
    elif context_page == "accounts":
        get_company_or_404(db, ctx, entity_id)


@router.post("/chat", response_model=NovaChatResponse)
def nova_chat(
    req: NovaChatRequest,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    _validate_entity(db, ctx, req.context_page, req.entity_id)
    result = NovaService.generate_chat_response(
        context_page=req.context_page,
        entity_id=req.entity_id,
        prompt_action=req.prompt_action,
        custom_message=req.custom_message,
        db=db,
        workspace_id=ctx.workspace.id,
        user=ctx.user,
        workspace_name=ctx.workspace.name,
    )
    return NovaChatResponse(**result)


@router.post("/outreach", response_model=NovaChatResponse)
def generate_outreach_endpoint(
    req: NovaChatRequest,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    if req.entity_id:
        get_lead_or_404(db, ctx, req.entity_id)
    result = NovaService.generate_chat_response(
        context_page="relationships",
        entity_id=req.entity_id,
        prompt_action=req.prompt_action,
        custom_message=req.custom_message,
        db=db,
        workspace_id=ctx.workspace.id,
        user=ctx.user,
        workspace_name=ctx.workspace.name,
    )
    return NovaChatResponse(**result)


@router.post("/company", response_model=NovaChatResponse)
def company_ai_endpoint(
    req: NovaChatRequest,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    if req.entity_id:
        get_company_or_404(db, ctx, req.entity_id)
    result = NovaService.generate_chat_response(
        context_page="accounts",
        entity_id=req.entity_id,
        prompt_action=req.prompt_action,
        custom_message=req.custom_message,
        db=db,
        workspace_id=ctx.workspace.id,
        user=ctx.user,
        workspace_name=ctx.workspace.name,
    )
    return NovaChatResponse(**result)


@router.post("/report-analysis", response_model=NovaChatResponse)
def report_analysis_endpoint(
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    result = NovaService.generate_chat_response(
        context_page="reports",
        entity_id=None,
        prompt_action="analysis",
        custom_message=None,
        db=db,
        workspace_id=ctx.workspace.id,
        user=ctx.user,
        workspace_name=ctx.workspace.name,
    )
    return NovaChatResponse(**result)
