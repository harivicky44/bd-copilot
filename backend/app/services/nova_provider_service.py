"""Provider-backed Nova generation.

Phase 3C deliberately uses only the text explicitly supplied in the request.
It does not read leads, companies, activities, opportunities, tasks, goals or
signals from the database and never creates or updates CRM records.
"""

from __future__ import annotations

import asyncio
import contextlib
from typing import Any, AsyncIterator, Optional

from fastapi import HTTPException

from backend.app.ai.errors import AIProviderError
from backend.app.ai.registry import get_adapter
from backend.app.ai.types import (
    AIMessage,
    AIRequest,
    AIStreamEvent,
    AIUsage,
    ProviderErrorInfo,
)
from backend.app.database import SessionLocal
from backend.app.schemas.schemas import NovaChatRequest
from backend.app.services.ai_provider_service import (
    get_workspace_credential,
    record_usage,
    resolve_selection,
)


DEFAULT_MAX_OUTPUT_TOKENS = 900
OPENAI_MAX_OUTPUT_TOKENS = 4_096
ANTHROPIC_MAX_OUTPUT_TOKENS = 4_096
DEFAULT_THINKING_LEVEL = "low"

_ACTION_INSTRUCTIONS = {
    "connection_note": "Write a concise LinkedIn connection message draft.",
    "first_message": "Write a first LinkedIn message draft.",
    "follow_up": "Write a polite LinkedIn follow-up message draft.",
    "email_draft": "Write a business email draft.",
    "meeting_agenda": "Write a meeting preparation agenda and talking points.",
    "proposal_note": "Write a concise proposal summary.",
    "company_intel": "Write a company summary using only the supplied text.",
    "best_services": "Recommend relevant services using only the supplied text.",
    "who_to_contact": "Suggest who to contact first using only the supplied text.",
    "hiring_signals": "Summarize hiring or growth signals using only the supplied text.",
    "analysis": "Write a concise analysis using only the supplied text.",
    "situation": "Write a concise business-development brief using only the supplied text.",
}

_ACTION_TITLES = {
    "connection_note": "Nova connection note draft",
    "first_message": "Nova first message draft",
    "follow_up": "Nova follow-up draft",
    "email_draft": "Nova email draft",
    "meeting_agenda": "Nova meeting preparation",
    "proposal_note": "Nova proposal note",
    "company_intel": "Nova account summary",
    "best_services": "Nova service recommendation",
    "who_to_contact": "Nova contact recommendation",
    "hiring_signals": "Nova hiring-signal summary",
    "analysis": "Nova analysis",
    "situation": "Nova business-development brief",
}

SYSTEM_INSTRUCTION = (
    "You are Nova, a business-development drafting assistant for a VFX and "
    "creative production studio. Use only the text supplied by the user. Do not "
    "invent CRM facts, names, figures, relationships, research or activities. "
    "If information is missing, say what is missing. Return a plain-text draft "
    "suitable for human review. Do not claim that any message was sent or any "
    "external action was taken."
)


def _provider_http_exception(
    exc: AIProviderError,
    *,
    usage_recorded: Optional[bool] = None,
) -> HTTPException:
    detail = exc.to_dict()
    if usage_recorded is not None:
        detail["usage_recorded"] = usage_recorded
    return HTTPException(status_code=exc.http_status or 502, detail=detail)


def _request_texts(req: NovaChatRequest) -> tuple[str, str]:
    source_text = (req.source_text or "").strip()
    custom_message = (req.custom_message or "").strip()
    if not source_text and not custom_message:
        raise HTTPException(
            status_code=422,
            detail=(
                "Provider mode requires source text or a message supplied in this "
                "request. Nova does not retrieve CRM records in Phase 3C."
            ),
        )
    return source_text, custom_message


def build_nova_request(
    req: NovaChatRequest,
    *,
    model_id: str,
    provider_key: str = "gemini",
) -> AIRequest:
    source_text, custom_message = _request_texts(req)
    instruction = _ACTION_INSTRUCTIONS.get(
        req.prompt_action or "",
        "Assist with the user's business-development request.",
    )
    sections = [instruction]
    if source_text:
        sections.extend(
            [
                "",
                "User-supplied source text (not verified CRM data):",
                source_text,
            ]
        )
    if custom_message:
        sections.extend(["", "User request:", custom_message])
    return AIRequest(
        model=model_id,
        messages=[
            AIMessage(role="system", content=SYSTEM_INSTRUCTION),
            AIMessage(role="user", content="\n".join(sections)),
        ],
        max_output_tokens=(
            OPENAI_MAX_OUTPUT_TOKENS
            if provider_key == "openai"
            else (
                ANTHROPIC_MAX_OUTPUT_TOKENS
                if provider_key == "anthropic"
                else DEFAULT_MAX_OUTPUT_TOKENS
            )
        ),
        thinking_level=DEFAULT_THINKING_LEVEL,
        response_format=req.response_format or "text",
        json_schema=req.json_schema,
    )


def _selection(req: NovaChatRequest, workspace_id: int, db) -> dict[str, Any]:
    provider_key = (req.provider or "").strip().lower()
    model_id = (req.model or "").strip()
    if not provider_key:
        raise HTTPException(
            status_code=422,
            detail="A provider must be selected for provider mode.",
        )
    if not model_id:
        raise HTTPException(
            status_code=422,
            detail="A model must be selected for provider mode.",
        )
    return resolve_selection(
        db,
        workspace_id=workspace_id,
        provider_key=provider_key,
        model_id=model_id,
    )


def _safe_usage_dict(usage: Optional[AIUsage]) -> Optional[dict[str, Any]]:
    return usage.model_dump() if usage is not None else None


def _record_provider_usage(
    *,
    workspace_id: int,
    user_id: int,
    provider_key: str,
    model_id: str,
    usage: Optional[AIUsage],
    request_id: Optional[str],
    status: str,
    request_source: str = "nova",
    error_code: Optional[str] = None,
) -> bool:
    metadata: dict[str, Any] = {}
    if error_code:
        metadata["error_code"] = error_code
    if usage is not None and usage.provider_usage:
        metadata["provider_usage"] = usage.provider_usage
    try:
        with SessionLocal() as db:
            record_usage(
                db,
                workspace_id=workspace_id,
                user_id=user_id,
                provider_key=provider_key,
                model_id=model_id,
                input_tokens=usage.input_tokens if usage else None,
                output_tokens=usage.output_tokens if usage else None,
                cached_input_tokens=usage.cached_input_tokens if usage else None,
                cache_creation_input_tokens=(
                    usage.cache_creation_input_tokens if usage else None
                ),
                reasoning_tokens=usage.reasoning_tokens if usage else None,
                total_tokens=usage.total_tokens if usage else None,
                request_source=request_source,
                status=status,
                provider_request_id=request_id,
                usage_metadata=metadata or None,
            )
        return True
    except Exception:
        return False


def generate_nova(
    db,
    req: NovaChatRequest,
    *,
    workspace_id: int,
    user_id: int,
) -> dict[str, Any]:
    selection = _selection(req, workspace_id, db)
    adapter = get_adapter(selection["provider_key"])
    credential = get_workspace_credential(
        db,
        workspace_id=workspace_id,
        provider_key=selection["provider_key"],
    )
    ai_request = build_nova_request(
        req,
        model_id=selection["model_id"],
        provider_key=selection["provider_key"],
    )
    try:
        response = adapter.generate(ai_request, credential)
    except AIProviderError as exc:
        usage_recorded = _record_provider_usage(
            workspace_id=workspace_id,
            user_id=user_id,
            provider_key=selection["provider_key"],
            model_id=selection["model_id"],
            usage=None,
            request_id=None,
            status="failed",
            error_code=exc.code,
        )
        raise _provider_http_exception(exc, usage_recorded=usage_recorded) from exc

    usage_recorded = _record_provider_usage(
        workspace_id=workspace_id,
        user_id=user_id,
        provider_key=selection["provider_key"],
        model_id=selection["model_id"],
        usage=response.usage,
        request_id=response.request_id,
        status="success",
    )
    title = _ACTION_TITLES.get(req.prompt_action or "", "Nova AI draft")
    metadata = {
        "data_scope": "explicit_request_only",
        "provider": response.provider_key,
        "model": selection["model_id"],
        "provider_model": response.model_id,
        "usage_recorded": usage_recorded,
    }
    return {
        "status": "success",
        "context_page": req.context_page,
        "response_title": title,
        "content": response.content,
        "suggested_actions": [],
        "metadata": metadata,
        "mode": "provider",
        "provider_key": response.provider_key,
        "model_id": response.model_id,
        "usage": _safe_usage_dict(response.usage),
        "request_id": response.request_id,
        "usage_recorded": usage_recorded,
    }


def prepare_nova_stream(
    db,
    req: NovaChatRequest,
    *,
    workspace_id: int,
    user_id: int,
) -> dict[str, Any]:
    if req.mode != "provider":
        raise HTTPException(
            status_code=422,
            detail="Streaming is available only for provider mode.",
        )
    selection = _selection(req, workspace_id, db)
    credential = get_workspace_credential(
        db,
        workspace_id=workspace_id,
        provider_key=selection["provider_key"],
    )
    return {
        "adapter": get_adapter(selection["provider_key"]),
        "credential": credential,
        "request": build_nova_request(
            req,
            model_id=selection["model_id"],
            provider_key=selection["provider_key"],
        ),
        "provider_key": selection["provider_key"],
        "model_id": selection["model_id"],
        "workspace_id": workspace_id,
        "user_id": user_id,
    }


async def stream_nova(prepared: dict[str, Any]) -> AsyncIterator[AIStreamEvent]:
    adapter = prepared["adapter"]
    request = prepared["request"]
    credential = prepared["credential"]
    provider_key = prepared["provider_key"]
    model_id = prepared["model_id"]
    workspace_id = prepared["workspace_id"]
    user_id = prepared["user_id"]
    usage: Optional[AIUsage] = None
    request_id: Optional[str] = None
    status = "success"
    error_code: Optional[str] = None
    recorded = False
    usage_recorded = True

    try:
        async with contextlib.aclosing(
            adapter.async_stream(request, credential)
        ) as provider_events:
            async for event in provider_events:
                if event.type == "start":
                    if event.request_id:
                        request_id = event.request_id
                    yield AIStreamEvent(type="start", request_id=request_id)
                elif event.type == "delta":
                    yield event
                elif event.type == "usage":
                    usage = event.usage or usage
                    if event.request_id:
                        request_id = event.request_id
                    yield AIStreamEvent(
                        type="usage",
                        usage=usage,
                        request_id=request_id,
                    )
                elif event.type == "done":
                    if event.request_id:
                        request_id = event.request_id
                    # The route wrapper records usage and emits its own completion.
                    break
                elif event.type == "error":
                    status = "failed"
                    error_code = event.error.code if event.error else "provider_error"
                    yield event
                    break
    except asyncio.CancelledError:
        status = "cancelled"
        raise
    except AIProviderError as exc:
        status = "failed"
        error_code = exc.code
        yield AIStreamEvent(
            type="error",
            request_id=request_id,
            error=ProviderErrorInfo(**exc.to_dict()),
        )
    except Exception:
        status = "failed"
        error_code = "provider_error"
        yield AIStreamEvent(
            type="error",
            request_id=request_id,
            error=ProviderErrorInfo(
                code="provider_error",
                message="Provider streaming failed safely.",
                provider_key=provider_key,
            ),
        )
    finally:
        if not recorded:
            recorded = True
            usage_recorded = _record_provider_usage(
                workspace_id=workspace_id,
                user_id=user_id,
                provider_key=provider_key,
                model_id=model_id,
                usage=usage,
                request_id=request_id,
                status=status,
                error_code=error_code,
            )

    if status == "success":
        yield AIStreamEvent(
            type="done",
            request_id=request_id,
            usage=usage,
            usage_recorded=usage_recorded,
            warning=(
                None
                if usage_recorded
                else "The response was generated, but usage could not be recorded."
            ),
        )
