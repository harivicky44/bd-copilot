import contextlib
import json

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from backend.app.ai.types import AIStreamEvent
from backend.app.ai.nova_service import NovaService
from backend.app.auth.dependencies import RequestContext, get_current_workspace
from backend.app.database import get_db
from backend.app.schemas.schemas import (
    NovaChatRequest,
    NovaChatResponse,
    NovaReportAnalysisRequest,
)
from backend.app.schemas.ai import AIContextPreviewRequest, AIContextPreviewResponse
from backend.app.services.nova_provider_service import (
    generate_nova,
    prepare_nova_stream,
    stream_nova,
)
from backend.app.services.crm_context_service import preview_context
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


def _provider_mode(req: NovaChatRequest) -> bool:
    return req.mode == "provider"


def _template_response(
    req: NovaChatRequest,
    db: Session,
    ctx: RequestContext,
    *,
    context_page: str | None = None,
    prompt_action: str | None = None,
) -> dict:
    result = NovaService.generate_chat_response(
        context_page=context_page or req.context_page,
        entity_id=req.entity_id,
        prompt_action=prompt_action or req.prompt_action,
        custom_message=req.custom_message,
        db=db,
        workspace_id=ctx.workspace.id,
        user=ctx.user,
        workspace_name=ctx.workspace.name,
    )
    result.setdefault("mode", "template")
    return result


@router.post("/context/preview", response_model=AIContextPreviewResponse)
def preview_nova_context(
    payload: AIContextPreviewRequest,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    return preview_context(
        db,
        ctx,
        provider_key=payload.provider,
        model_id=payload.model,
        context_scope=payload.context_scope,
        context_page=payload.context_page,
        entity_id=payload.entity_id,
        record_type=payload.record_type,
        context_categories=payload.context_categories,
        include_free_text=payload.include_free_text,
        redact_sensitive=payload.redact_sensitive,
        confirm_unredacted_sensitive=payload.confirm_unredacted_sensitive,
    )


@router.post("/chat", response_model=NovaChatResponse)
def nova_chat(
    req: NovaChatRequest,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    if _provider_mode(req):
        return generate_nova(db, req, ctx=ctx)
    _validate_entity(db, ctx, req.context_page, req.entity_id)
    return _template_response(req, db, ctx)


@router.post("/chat/stream")
async def nova_chat_stream(
    req: NovaChatRequest,
    request: Request,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    prepared = prepare_nova_stream(db, req, ctx=ctx)

    def sse(event: AIStreamEvent) -> str:
        payload = json.dumps(event.model_dump(mode="json"), separators=(",", ":"))
        return f"event: {event.type}\ndata: {payload}\n\n"

    async def event_stream():
        async with contextlib.aclosing(stream_nova(prepared)) as events:
            async for event in events:
                if await request.is_disconnected():
                    break
                yield sse(event)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@router.post("/outreach", response_model=NovaChatResponse)
def generate_outreach_endpoint(
    req: NovaChatRequest,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    if _provider_mode(req):
        return generate_nova(db, req, ctx=ctx)
    if req.entity_id:
        get_lead_or_404(db, ctx, req.entity_id)
    return _template_response(
        req,
        db,
        ctx,
        context_page="relationships",
    )


@router.post("/company", response_model=NovaChatResponse)
def company_ai_endpoint(
    req: NovaChatRequest,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    if _provider_mode(req):
        return generate_nova(db, req, ctx=ctx)
    if req.entity_id:
        get_company_or_404(db, ctx, req.entity_id)
    return _template_response(req, db, ctx, context_page="accounts")


@router.post("/report-analysis", response_model=NovaChatResponse)
def report_analysis_endpoint(
    req: NovaReportAnalysisRequest | None = None,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    if req is not None and _provider_mode(req):
        return generate_nova(db, req, ctx=ctx)
    template_req = req or NovaChatRequest(
        context_page="reports",
        prompt_action="analysis",
    )
    return _template_response(
        template_req,
        db,
        ctx,
        context_page="reports",
        prompt_action="analysis",
    )
