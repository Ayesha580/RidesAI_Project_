"""
Guarded Action Execution Engine for the UK/USA Large Client Enterprise Copilot.
Every proposed action stays in `proposed` state until explicitly approved or rejected by an owner.
"""

from datetime import datetime, time, timedelta
from typing import Any, Dict, Iterable, List, Tuple

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime

from companies.models import BusinessKnowledge
from operations.crm_ems_views import _phone_match_key, _sync_restaurant_guest_vip
from operations.dispatch_views import create_dispatch_ticket_atomic
from operations.integrations_service import deliver_to_webhook
from operations.models import (
    Customer,
    CustomerCRMProfile,
    CustomerFollowUp,
    DepartmentWebhook,
    EnterpriseCopilotActionLog,
)

ALLOWED_COPILOT_ACTIONS = frozenset({
    "create_crm_followup",
    "tag_crm_customer",
    "create_dispatch_ticket",
    "add_knowledge_base_entry",
    "trigger_webhook_event",
})


class ActionExecutionError(Exception):
    """Raised when an Enterprise Copilot action cannot be executed cleanly."""


def _first_text(mapping: Dict[str, Any], keys: Iterable[str], *fallbacks: Any) -> str:
    if isinstance(mapping, dict):
        for key in keys:
            val = mapping.get(key)
            if isinstance(val, list) and val:
                joined = ", ".join(
                    (
                        f"{x.get('quantity') or x.get('qty') or 1}x {x.get('name') or x.get('title') or x.get('item') or ''}".strip()
                        if isinstance(x, dict)
                        else str(x).strip()
                    )
                    for x in val
                ).strip(", ")
                if joined:
                    return joined
            elif val is not None:
                clean = str(val).strip()
                if clean:
                    return clean
    for fb in fallbacks:
        if fb is not None:
            clean = str(fb).strip()
            if clean:
                return clean
    return ""


def _normalize_priority(raw: Any) -> str:
    val = str(raw or "").strip().lower()
    if val in ("urgent", "high", "critical", "p1", "asap", "immediate", "rush", "emergency"):
        return "urgent"
    return "normal"


def normalize_action_payload(
    action_type: str,
    payload: Any,
    *,
    title: str = "",
    rationale: str = "",
    fallback_summary: str = "",
) -> Dict[str, Any]:
    """
    Normalizes LLM-generated or sparse payloads into canonical keys expected by each
    action handler so minor key variations or missing fields still execute cleanly.
    """
    src: Dict[str, Any] = dict(payload) if isinstance(payload, dict) else {}
    clean_title = str(title or "").strip()
    clean_rationale = str(rationale or "").strip()
    clean_fallback = str(fallback_summary or "").strip()

    if action_type == "create_dispatch_ticket":
        target_dept = _first_text(
            src,
            ("target_department", "department", "dept", "team", "station"),
            "operations",
        ).lower()
        source_dept = _first_text(
            src,
            ("source_department", "source", "origin_department"),
            "copilot",
        ).lower()
        summary_text = _first_text(
            src,
            ("items_summary", "summary", "items", "description", "details", "reason", "task", "message", "title"),
            clean_title,
            clean_rationale,
            clean_fallback,
            "Enterprise Copilot Dispatch Request",
        )
        notes_text = _first_text(
            src,
            ("notes", "note", "description", "details", "reason", "message", "summary"),
            clean_rationale,
            clean_title,
        )
        return {
            **src,
            "target_department": target_dept[:64] or "operations",
            "source_department": source_dept[:64] or "copilot",
            "items_summary": summary_text,
            "notes": notes_text,
            "priority": _normalize_priority(src.get("priority")),
            "customer_name": _first_text(src, ("customer_name", "customer", "client_name", "guest_name", "patient_name"))[:150],
            "customer_phone": _first_text(src, ("customer_phone", "phone", "contact_phone", "mobile"))[:40],
        }

    if action_type == "create_crm_followup":
        fu_title = _first_text(
            src,
            ("title", "subject", "task", "summary", "action", "description"),
            clean_title,
            clean_rationale,
            "Enterprise Copilot Follow-Up",
        )[:200]
        notes_text = _first_text(
            src,
            ("notes", "note", "description", "details", "reason", "summary", "message"),
            clean_rationale,
            clean_fallback,
        )
        out = {
            **src,
            "title": fu_title,
            "notes": notes_text,
            "customer_name": _first_text(src, ("customer_name", "customer", "client_name", "guest_name", "name"))[:160],
            "customer_phone": _first_text(src, ("customer_phone", "phone", "contact_phone", "mobile"))[:40],
            "assigned_to": _first_text(src, ("assigned_to", "owner", "assignee", "staff_name"))[:120],
        }
        due_val = _first_text(src, ("due_at", "due_date", "scheduled_for"))
        if due_val:
            out["due_at"] = due_val
        return out

    if action_type == "tag_crm_customer":
        raw_segment = _first_text(src, ("segment", "tier", "status"), "vip").lower()
        seg_alias = {
            "vip": CustomerCRMProfile.SEGMENT_VIP,
            "high_value": CustomerCRMProfile.SEGMENT_VIP,
            "priority": CustomerCRMProfile.SEGMENT_VIP,
            "wholesale": CustomerCRMProfile.SEGMENT_WHOLESALE,
            "b2b": CustomerCRMProfile.SEGMENT_WHOLESALE,
            "enterprise": CustomerCRMProfile.SEGMENT_WHOLESALE,
            "at_risk": CustomerCRMProfile.SEGMENT_AT_RISK,
            "churn": CustomerCRMProfile.SEGMENT_AT_RISK,
            "regular": CustomerCRMProfile.SEGMENT_REGULAR,
        }
        tags_val = src.get("tags")
        if tags_val is None:
            tags_val = src.get("tag") or src.get("labels") or src.get("label") or []
        return {
            **src,
            "customer_name": _first_text(src, ("customer_name", "customer", "client_name", "guest_name", "name"))[:160],
            "customer_phone": _first_text(src, ("customer_phone", "phone", "contact_phone", "mobile"))[:40],
            "segment": seg_alias.get(raw_segment, CustomerCRMProfile.SEGMENT_VIP),
            "tags": tags_val,
            "notes": _first_text(
                src,
                ("notes", "internal_notes", "note", "description", "reason", "summary"),
                clean_rationale,
                clean_title,
            ),
        }

    if action_type == "add_knowledge_base_entry":
        kb_title = _first_text(
            src,
            ("title", "topic", "heading", "question", "name"),
            clean_title,
            _first_text(src, ("summary", "description")),
            "Enterprise Copilot Reference",
        )[:200]
        kb_content = _first_text(
            src,
            ("content", "body", "text", "answer", "description", "details", "summary", "notes", "note", "policy"),
            clean_rationale,
            clean_fallback,
            kb_title,
        )
        raw_type = _first_text(src, ("entry_type", "type", "category"), "procedure").lower()
        type_alias = {
            "faq": "faq",
            "qa": "faq",
            "policy": "policy",
            "rule": "policy",
            "sla": "policy",
            "procedure": "procedure",
            "sop": "procedure",
            "process": "procedure",
            "approved_response": "approved_response",
            "support": "support",
        }
        return {
            **src,
            "title": kb_title,
            "content": kb_content,
            "entry_type": type_alias.get(raw_type, "procedure"),
        }

    if action_type == "trigger_webhook_event":
        dept = _first_text(src, ("department", "target_department", "dept"), "all").lower()
        evt = _first_text(src, ("event_type", "event", "type"), "copilot.insight")[:64]
        raw_data = src.get("data") if isinstance(src.get("data"), dict) else dict(src)
        if not raw_data and (clean_title or clean_rationale):
            raw_data = {"title": clean_title, "rationale": clean_rationale}
        return {
            **src,
            "department": dept or "all",
            "event_type": evt or "copilot.insight",
            "data": raw_data,
        }

    return src


def serialize_action_log(log: EnterpriseCopilotActionLog) -> Dict[str, Any]:
    return {
        "id": log.id,
        "session_id": log.session_id,
        "action_type": log.action_type,
        "title": log.title,
        "rationale": log.rationale,
        "payload": log.payload if isinstance(log.payload, dict) else {},
        "status": log.status,
        "result_summary": log.result_summary,
        "executed_by": (
            getattr(log.executed_by, "email", "") or getattr(log.executed_by, "username", "")
            if log.executed_by_id and getattr(log, "executed_by", None)
            else ""
        ),
        "created_at": log.created_at.isoformat() if log.created_at else None,
        "updated_at": log.updated_at.isoformat() if log.updated_at else None,
    }


def _find_customer_for_company(company, phone: str = "", name: str = ""):
    pkey = _phone_match_key(phone)
    if pkey and len(pkey) >= 7:
        match = Customer.objects.filter(company=company, phone__icontains=pkey).order_by("-id").first()
        if match:
            return match
    clean_name = str(name or "").strip()
    if clean_name:
        return Customer.objects.filter(company=company, name__iexact=clean_name).order_by("-id").first()
    return None


def _run_create_crm_followup(company, payload: Dict[str, Any], user) -> str:
    title = _first_text(payload, ("title", "subject", "task", "summary"), "Enterprise Copilot Follow-Up")[:200]
    customer_name = _first_text(payload, ("customer_name", "customer", "client_name", "name"))[:160]
    customer_phone = _first_text(payload, ("customer_phone", "phone", "contact_phone"))[:40]
    notes = _first_text(payload, ("notes", "note", "description", "details", "reason", "summary"))
    assigned_to = _first_text(payload, ("assigned_to", "owner", "assignee"))[:120]

    raw_due = _first_text(payload, ("due_at", "due_date", "scheduled_for"))
    due_at = parse_datetime(raw_due) if raw_due else None
    if due_at is None and raw_due:
        parsed_d = parse_date(raw_due)
        if parsed_d is not None:
            due_at = datetime.combine(parsed_d, time(10, 0))
    if due_at is None:
        due_at = timezone.now() + timedelta(days=1)
    elif timezone.is_naive(due_at):
        due_at = timezone.make_aware(due_at, timezone.get_current_timezone())

    customer = _find_customer_for_company(company, phone=customer_phone, name=customer_name)
    if customer and not customer_phone:
        customer_phone = customer.phone
    if customer and not customer_name:
        customer_name = customer.name

    crm_profile = None
    if customer_phone:
        pkey = _phone_match_key(customer_phone)
        crm_profile = CustomerCRMProfile.objects.filter(company=company, customer_phone=customer_phone).first()
        if not crm_profile and len(pkey) >= 7:
            crm_profile = CustomerCRMProfile.objects.filter(company=company, customer_phone__icontains=pkey).first()

    fu = CustomerFollowUp.objects.create(
        company=company,
        customer=customer,
        crm_profile=crm_profile,
        customer_name=customer_name,
        customer_phone=customer_phone,
        title=title,
        notes=notes,
        due_at=due_at,
        status=CustomerFollowUp.STATUS_PENDING,
        assigned_to=assigned_to,
        created_by=user,
    )
    target_desc = customer_name or customer_phone or "company account"
    return f"Created CRM follow-up #{fu.id} ('{fu.title}') for {target_desc}."


def _run_tag_crm_customer(company, payload: Dict[str, Any], user) -> str:
    customer_phone = _first_text(payload, ("customer_phone", "phone", "contact_phone"))[:40]
    customer_name = _first_text(payload, ("customer_name", "customer", "client_name", "name"))[:160]
    segment = str(payload.get("segment") or CustomerCRMProfile.SEGMENT_VIP).strip().lower()
    valid_segments = {c[0] for c in CustomerCRMProfile.SEGMENT_CHOICES}
    if segment not in valid_segments:
        segment = CustomerCRMProfile.SEGMENT_VIP

    customer = _find_customer_for_company(company, phone=customer_phone, name=customer_name)
    if customer and not customer_phone:
        customer_phone = customer.phone
    if customer and not customer_name:
        customer_name = customer.name

    profile = None
    if customer_phone:
        pkey = _phone_match_key(customer_phone)
        profile = CustomerCRMProfile.objects.filter(company=company, customer_phone=customer_phone).first()
        if not profile and len(pkey) >= 7:
            profile = CustomerCRMProfile.objects.filter(company=company, customer_phone__icontains=pkey).first()
    elif customer_name:
        profile = CustomerCRMProfile.objects.filter(company=company, customer_name__iexact=customer_name).first()
        if profile:
            customer_phone = profile.customer_phone

    if not customer_phone:
        raise ActionExecutionError("customer_phone is required (or specify an existing customer_name with a phone on file).")

    raw_tags = payload.get("tags")
    if isinstance(raw_tags, str):
        incoming_tags = [t.strip() for t in raw_tags.split(",") if t.strip()]
    elif isinstance(raw_tags, list):
        incoming_tags = [str(t).strip() for t in raw_tags if str(t).strip()]
    else:
        incoming_tags = []

    note_addition = _first_text(payload, ("notes", "internal_notes", "note", "description", "reason", "summary"))
    if profile:
        existing_tags = profile.tags if isinstance(profile.tags, list) else []
        merged_tags = list(dict.fromkeys([*existing_tags, *incoming_tags]))[:15]
        profile.segment = segment
        if incoming_tags:
            profile.tags = merged_tags
        if customer_name and not profile.customer_name:
            profile.customer_name = customer_name
        if note_addition:
            profile.internal_notes = (
                f"{profile.internal_notes}\n{note_addition}".strip() if profile.internal_notes else note_addition
            )
        if customer and not profile.customer_id:
            profile.customer = customer
        profile.save()
    else:
        profile = CustomerCRMProfile.objects.create(
            company=company,
            customer=customer,
            customer_name=customer_name or "Customer",
            customer_phone=customer_phone,
            segment=segment,
            tags=incoming_tags[:15],
            internal_notes=note_addition,
        )

    _sync_restaurant_guest_vip(company, profile.customer_phone, profile.segment == CustomerCRMProfile.SEGMENT_VIP, profile.customer_name)
    return f"Updated CRM profile '{profile.customer_name or profile.customer_phone}' to segment '{profile.segment}' (tags: {', '.join(profile.tags or []) or 'none'})."


def _run_create_dispatch_ticket(company, payload: Dict[str, Any], user) -> str:
    target_department = _first_text(
        payload,
        ("target_department", "department", "dept", "team", "station"),
        "operations",
    ).lower()
    source_department = _first_text(payload, ("source_department", "source"), "copilot").lower()
    items_summary = _first_text(
        payload,
        ("items_summary", "summary", "items", "description", "details", "reason", "task", "message", "title"),
        "Enterprise Copilot Dispatch Request",
    )
    notes = _first_text(payload, ("notes", "note", "description", "details", "reason", "message"))
    priority = _normalize_priority(payload.get("priority"))
    customer_name = _first_text(payload, ("customer_name", "customer", "client_name", "guest_name"))
    customer_phone = _first_text(payload, ("customer_phone", "phone", "contact_phone"))

    ticket = create_dispatch_ticket_atomic(
        company,
        target_department=target_department,
        source_department=source_department,
        customer_name=customer_name,
        customer_phone=customer_phone,
        items_summary=items_summary,
        notes=notes,
        priority=priority,
        created_by=user,
    )
    return f"Created Zero-Wait Dispatch ticket {ticket.ticket_code} for '{ticket.target_department}' ({ticket.priority})."


def _run_add_knowledge_base_entry(company, payload: Dict[str, Any], user) -> str:
    title = _first_text(
        payload,
        ("title", "topic", "heading", "question", "name", "summary"),
        "Enterprise Copilot Reference",
    )[:200]
    content = _first_text(
        payload,
        ("content", "body", "text", "answer", "description", "details", "summary", "notes", "note", "policy"),
        title,
    )
    entry_type = _first_text(payload, ("entry_type", "type", "category"), "procedure").lower()
    valid_types = {c[0] for c in BusinessKnowledge.TYPES}
    if entry_type not in valid_types:
        entry_type = "procedure"

    entry = BusinessKnowledge.objects.create(
        company=company,
        entry_type=entry_type,
        title=title,
        content=content,
        is_approved=True,
        is_active=True,
        source="suggested",
    )
    return f"Added Knowledge Base {entry.entry_type} entry #{entry.id}: '{entry.title}'."


def _run_trigger_webhook_event(company, payload: Dict[str, Any], user) -> str:
    department = _first_text(payload, ("department", "target_department", "dept"), "all").lower()
    event_type = _first_text(payload, ("event_type", "event", "type"), "copilot.insight")[:64]
    event_data = payload.get("data") if isinstance(payload.get("data"), dict) else dict(payload)

    hooks = list(DepartmentWebhook.objects.filter(company=company, is_active=True))
    matching = [
        h for h in hooks
        if (h.department or "all").strip().lower() in ("all", "", department)
    ]
    if not matching:
        raise ActionExecutionError("No active DepartmentWebhook endpoints configured for this company/department.")

    delivered = 0
    failed = 0
    for hook in matching:
        log = deliver_to_webhook(hook, event_type=event_type, department=department, payload=event_data)
        if log.status == "success":
            delivered += 1
        else:
            failed += 1
    return f"Dispatched webhook '{event_type}' to {len(matching)} endpoint(s): {delivered} succeeded, {failed} failed."


_ACTION_HANDLERS = {
    "create_crm_followup": _run_create_crm_followup,
    "tag_crm_customer": _run_tag_crm_customer,
    "create_dispatch_ticket": _run_create_dispatch_ticket,
    "add_knowledge_base_entry": _run_add_knowledge_base_entry,
    "trigger_webhook_event": _run_trigger_webhook_event,
}


def execute_copilot_action(action_log: EnterpriseCopilotActionLog, user) -> Tuple[EnterpriseCopilotActionLog, str]:
    err_to_raise: ActionExecutionError | None = None
    locked_result: EnterpriseCopilotActionLog | None = None
    summary_result = ""

    with transaction.atomic():
        locked = EnterpriseCopilotActionLog.objects.select_for_update().select_related("company").get(pk=action_log.pk)
        if locked.status != EnterpriseCopilotActionLog.STATUS_PROPOSED:
            raise ActionExecutionError(f"Action #{locked.id} is already '{locked.status}' and cannot be executed again.")
        if locked.action_type not in ALLOWED_COPILOT_ACTIONS:
            locked.status = EnterpriseCopilotActionLog.STATUS_FAILED
            locked.result_summary = f"Unsupported action type: {locked.action_type}"
            locked.executed_by = user
            locked.save(update_fields=["status", "result_summary", "executed_by", "updated_at"])
            err_to_raise = ActionExecutionError(locked.result_summary)
        else:
            handler = _ACTION_HANDLERS[locked.action_type]
            raw_payload = locked.payload if isinstance(locked.payload, dict) else {}
            payload = normalize_action_payload(
                locked.action_type,
                raw_payload,
                title=locked.title,
                rationale=locked.rationale,
                fallback_summary=locked.result_summary,
            )
            try:
                with transaction.atomic():
                    summary_result = handler(locked.company, payload, user)
                locked.payload = payload
                locked.status = EnterpriseCopilotActionLog.STATUS_EXECUTED
                locked.result_summary = summary_result
                locked.executed_by = user
                locked.save(update_fields=["payload", "status", "result_summary", "executed_by", "updated_at"])
                locked_result = locked
            except ActionExecutionError as exc:
                locked.status = EnterpriseCopilotActionLog.STATUS_FAILED
                locked.result_summary = str(exc)
                locked.executed_by = user
                locked.save(update_fields=["status", "result_summary", "executed_by", "updated_at"])
                err_to_raise = exc
            except Exception as exc:
                locked.status = EnterpriseCopilotActionLog.STATUS_FAILED
                locked.result_summary = f"Execution error: {exc}"
                locked.executed_by = user
                locked.save(update_fields=["status", "result_summary", "executed_by", "updated_at"])
                err_to_raise = ActionExecutionError(locked.result_summary)

    if err_to_raise is not None:
        raise err_to_raise
    return locked_result, summary_result


def reject_copilot_action(
    action_log: EnterpriseCopilotActionLog,
    user,
    reason: str = "",
) -> EnterpriseCopilotActionLog:
    with transaction.atomic():
        locked = EnterpriseCopilotActionLog.objects.select_for_update().get(pk=action_log.pk)
        if locked.status != EnterpriseCopilotActionLog.STATUS_PROPOSED:
            raise ActionExecutionError(f"Action #{locked.id} is already '{locked.status}'.")
        clean_reason = str(reason or "").strip()
        locked.status = EnterpriseCopilotActionLog.STATUS_REJECTED
        locked.result_summary = clean_reason or "Rejected by business owner."
        locked.executed_by = user
        locked.save(update_fields=["status", "result_summary", "executed_by", "updated_at"])
        return locked
