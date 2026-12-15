"""
magicpin AI Challenge — Vera Merchant AI Assistant Bot (bot.py)
Exposes 5 required HTTP endpoints (+ optional /v1/teardown) and implements compose().
"""

import os
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from fastapi import FastAPI, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from composer import compose as compose_message
from conversation_handlers import ConversationHandler

app = FastAPI(title="Vera AI Merchant Assistant", version="1.1.0")
START_TIME = time.time()

VALID_SCOPES = {"category", "merchant", "customer", "trigger"}
MAX_ACTIONS_PER_TICK = 20
MAX_ACTIONS_PER_MERCHANT_PER_TICK = 2

# In-memory context store: (scope, context_id) -> {"version": int, "payload": dict}
contexts: Dict[Tuple[str, str], Dict[str, Any]] = {}
# Cross-tick dedup: (merchant_id, customer_id_or_empty, suppression_key) -> True
sent_suppression: Dict[Tuple[str, str, str], bool] = {}
# Triggers already initiated via /v1/tick
sent_triggers: set[str] = set()
# Merchants/customers who explicitly opted out
opted_out_entities: set[Tuple[str, str]] = set()

handler = ConversationHandler()


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _parse_iso(ts: Optional[str]) -> Optional[datetime]:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=status.HTTP_400_BAD_REQUEST,
        content={
            "accepted": False,
            "reason": "invalid_body",
            "details": str(exc.errors())[:500],
        },
    )


@app.exception_handler(Exception)
async def catch_all_exception_handler(request: Request, exc: Exception):
    if request.url.path == "/v1/tick":
        return JSONResponse(status_code=200, content={"actions": []})
    if request.url.path == "/v1/reply":
        return JSONResponse(
            status_code=200,
            content={
                "action": "send",
                "body": "Got it — noted. Would you like me to proceed with this update?",
                "cta": "binary_yes_no",
                "rationale": "Graceful fallback on unexpected internal error.",
            },
        )
    return JSONResponse(
        status_code=status.HTTP_400_BAD_REQUEST,
        content={"accepted": False, "reason": "internal_error", "details": str(exc)[:300]},
    )


def compose(category: dict, merchant: dict, trigger: dict, customer: dict | None = None) -> dict:
    """
    Required canonical composition entry point (§7.1).
    Inputs: dicts loaded from JSON.
    Returns dict: {body, cta, send_as, suppression_key, rationale, ...}
    """
    return compose_message(category, merchant, trigger, customer)


@app.get("/v1/healthz")
async def healthz():
    counts = {"category": 0, "merchant": 0, "customer": 0, "trigger": 0}
    for (scope, _), _ in contexts.items():
        if scope in counts:
            counts[scope] += 1

    return {
        "status": "ok",
        "uptime_seconds": int(time.time() - START_TIME),
        "contexts_loaded": counts,
    }


@app.get("/v1/metadata")
async def metadata():
    return {
        "team_name": "Jitender",
        "team_members": ["Jitender"],
        "model": "composer-v2 (deterministic-4-context)",
        "approach": "4-context deterministic composition engine with trigger-specific grounding, category voice tuning, cross-tick deduplication, and stateful multi-turn routing",
        "contact_email": "jitender_ug23@nsut.ac.in",
        "version": "1.1.0",
        "submitted_at": _utcnow_iso(),
    }


class ContextPushRequest(BaseModel):
    scope: str
    context_id: str
    version: int
    payload: Dict[str, Any]
    delivered_at: Optional[str] = None


@app.post("/v1/context")
async def push_context(body: ContextPushRequest, response: Response):
    if body.scope not in VALID_SCOPES:
        response.status_code = status.HTTP_400_BAD_REQUEST
        return {
            "accepted": False,
            "reason": "invalid_scope",
            "details": f"Unknown scope '{body.scope}'. Expected one of: {sorted(VALID_SCOPES)}",
        }

    key = (body.scope, body.context_id)
    cur = contexts.get(key)
    if cur and cur["version"] >= body.version:
        response.status_code = status.HTTP_409_CONFLICT
        return {
            "accepted": False,
            "reason": "stale_version",
            "current_version": cur["version"],
        }

    contexts[key] = {
        "version": body.version,
        "payload": body.payload,
    }

    return {
        "accepted": True,
        "ack_id": f"ack_{body.context_id}_v{body.version}",
        "stored_at": _utcnow_iso(),
    }


class TickRequest(BaseModel):
    now: str
    available_triggers: List[str] = []


@app.post("/v1/tick")
async def tick(body: TickRequest):
    now_dt = _parse_iso(body.now)

    # Gather eligible triggers safely so one malformed trigger never breaks the tick
    candidates: List[Tuple[int, str, Dict[str, Any]]] = []
    for trg_id in body.available_triggers:
        try:
            if trg_id in sent_triggers:
                continue
            trg_item = contexts.get(("trigger", trg_id))
            if not trg_item:
                continue
            trg = trg_item["payload"]

            expires_dt = _parse_iso(trg.get("expires_at"))
            if now_dt and expires_dt and now_dt > expires_dt:
                continue

            raw_urg = trg.get("urgency", 1)
            urgency = int(raw_urg) if isinstance(raw_urg, (int, float)) or (isinstance(raw_urg, str) and raw_urg.isdigit()) else 1
            candidates.append((urgency, trg_id, trg))
        except Exception:
            continue

    # Higher urgency first; preserve original order as tiebreaker
    candidates.sort(key=lambda x: -x[0])

    actions = []
    seen_conv_pairs = set()
    merchant_tick_counts: Dict[str, int] = {}

    for _, trg_id, trg in candidates:
        if len(actions) >= MAX_ACTIONS_PER_TICK:
            break

        try:
            trg_payload = trg.get("payload") or {}
            merchant_id = trg.get("merchant_id") or trg_payload.get("merchant_id")
            if not merchant_id:
                continue
            if merchant_tick_counts.get(merchant_id, 0) >= MAX_ACTIONS_PER_MERCHANT_PER_TICK:
                continue

            m_item = contexts.get(("merchant", merchant_id))
            if not m_item:
                continue
            merchant = m_item["payload"]

            cust_id = trg.get("customer_id") or trg_payload.get("customer_id")
            scope = trg.get("scope", "merchant")

            # Respect opt-outs
            if scope == "customer" and cust_id:
                if ("customer", cust_id) in opted_out_entities:
                    continue
            elif ("merchant", merchant_id) in opted_out_entities:
                continue

            cat_slug = merchant.get("category_slug", "dentists")
            c_item = contexts.get(("category", cat_slug))
            category = c_item["payload"] if c_item else {"slug": cat_slug}

            customer = None
            if scope == "customer":
                if not cust_id:
                    continue
                cust_item = contexts.get(("customer", cust_id))
                if not cust_item:
                    continue
                customer = cust_item["payload"]
                prefs = customer.get("preferences") or {}
                consent = customer.get("consent") or {}
                if prefs.get("reminder_opt_in") is False:
                    continue
                if "scope" in consent and isinstance(consent["scope"], list) and len(consent["scope"]) == 0:
                    continue
            elif cust_id:
                cust_item = contexts.get(("customer", cust_id))
                if cust_item:
                    customer = cust_item["payload"]

            suppression_key = trg.get("suppression_key", f"{trg.get('kind', 'nudge')}:{merchant_id}")
            dedup_key = (merchant_id, cust_id or "", suppression_key)
            if sent_suppression.get(dedup_key):
                continue

            conv_id = f"conv_{merchant_id}_{trg_id}"
            if (merchant_id, conv_id) in seen_conv_pairs or conv_id in handler.state:
                continue

            composed = compose(category, merchant, trg, customer)
            if not composed.get("body"):
                continue

            seen_conv_pairs.add((merchant_id, conv_id))
            merchant_tick_counts[merchant_id] = merchant_tick_counts.get(merchant_id, 0) + 1
            sent_suppression[dedup_key] = True
            sent_triggers.add(trg_id)

            handler.register_outbound(
                conv_id=conv_id,
                merchant_id=merchant_id,
                customer_id=cust_id,
                trigger_id=trg_id,
                body=composed["body"],
            )

            actions.append({
                "conversation_id": conv_id,
                "merchant_id": merchant_id,
                "customer_id": cust_id,
                "send_as": composed["send_as"],
                "trigger_id": trg_id,
                "template_name": composed.get("template_name", "vera_generic_v1"),
                "template_params": composed.get("template_params", []),
                "body": composed["body"],
                "cta": composed["cta"],
                "suppression_key": suppression_key,
                "rationale": composed["rationale"],
            })
        except Exception:
            continue

    return {"actions": actions}


class ReplyRequest(BaseModel):
    conversation_id: str
    merchant_id: Optional[str] = None
    customer_id: Optional[str] = None
    from_role: str = "merchant"
    message: str
    received_at: Optional[str] = None
    turn_number: int = 2


@app.post("/v1/reply")
async def reply(body: ReplyRequest):
    conv_meta = handler.state.get(body.conversation_id, {})
    eff_merchant_id = body.merchant_id or conv_meta.get("merchant_id")
    eff_customer_id = body.customer_id or conv_meta.get("customer_id")
    eff_trigger_id = conv_meta.get("trigger_id")

    merchant_ctx = None
    if eff_merchant_id:
        m_item = contexts.get(("merchant", eff_merchant_id))
        if m_item:
            merchant_ctx = m_item["payload"]

    category_ctx = None
    if merchant_ctx:
        cat_slug = merchant_ctx.get("category_slug")
        if cat_slug:
            c_item = contexts.get(("category", cat_slug))
            if c_item:
                category_ctx = c_item["payload"]

    trigger_ctx = None
    if eff_trigger_id:
        t_item = contexts.get(("trigger", eff_trigger_id))
        if t_item:
            trigger_ctx = t_item["payload"]

    customer_ctx = None
    if eff_customer_id:
        cust_item = contexts.get(("customer", eff_customer_id))
        if cust_item:
            customer_ctx = cust_item["payload"]

    res = handler.handle_reply(
        conv_id=body.conversation_id,
        merchant_id=eff_merchant_id,
        customer_id=eff_customer_id,
        from_role=body.from_role,
        message=body.message,
        turn_number=body.turn_number,
        merchant_context=merchant_ctx,
        category_context=category_ctx,
        trigger_context=trigger_ctx,
        customer_context=customer_ctx,
    )

    if res.get("action") == "end" and res.get("opt_out"):
        if body.from_role == "customer" and eff_customer_id:
            opted_out_entities.add(("customer", eff_customer_id))
        elif eff_merchant_id:
            opted_out_entities.add(("merchant", eff_merchant_id))

    # Return only contract fields
    res.pop("opt_out", None)
    return res


@app.post("/v1/teardown")
async def teardown():
    contexts.clear()
    sent_suppression.clear()
    sent_triggers.clear()
    opted_out_entities.clear()
    handler.state.clear()
    return {"status": "wiped"}


if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", 8080))
    uvicorn.run("bot:app", host="0.0.0.0", port=port, reload=False)
