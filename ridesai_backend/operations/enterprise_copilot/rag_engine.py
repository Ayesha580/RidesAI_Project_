"""
Grounded Document Vault RAG & Proactive Strategic Insights Engine
for UK / USA Large Client Enterprise Copilot.
"""

from datetime import timedelta
import json
import logging
import re
from typing import Any, Dict, List, Optional, Tuple

from django.conf import settings
from django.db.models import Count, Sum
from django.utils import timezone

from companies.models import BusinessKnowledge, CatalogItem
from operations.models import (
    CustomerCRMProfile,
    CustomerFollowUp,
    DepartmentWebhook,
    DispatchTicket,
    EnterpriseCopilotActionLog,
    EnterpriseCopilotMessage,
    EnterpriseCopilotSession,
    EnterpriseDocument,
    EnterpriseDocumentChunk,
    Order,
    OrderItem,
)
from .actions import (
    ALLOWED_COPILOT_ACTIONS,
    ActionExecutionError,
    execute_copilot_action,
    normalize_action_payload,
)

logger = logging.getLogger("operations.enterprise_copilot")

_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "what", "when", "where",
    "which", "who", "how", "why", "are", "was", "were", "have", "has", "had",
    "will", "can", "could", "would", "should", "our", "your", "their", "about",
    "into", "across", "based", "check", "show", "give", "tell", "list", "please",
    "all", "any", "docs", "document", "documents", "vault", "company",
}


def _tokenize_query(query: str) -> List[str]:
    tokens = re.findall(r"[a-z0-9]{2,}", str(query or "").lower())
    seen = set()
    out: List[str] = []
    for tok in tokens:
        if tok in _STOPWORDS or tok in seen:
            continue
        seen.add(tok)
        out.append(tok)
    return out


def retrieve_relevant_chunks(company, query: str, top_k: int = 6) -> List[Dict[str, Any]]:
    """
    Retrieves the top relevant EnterpriseDocumentChunk rows strictly belonging to `company`.
    Scores exact query phrases + token matches against chunk content and document title/category.
    """
    chunks = list(
        EnterpriseDocumentChunk.objects.filter(
            company=company,
            document__status=EnterpriseDocument.STATUS_READY,
        )
        .select_related("document")
        .order_by("-document__created_at", "chunk_index")[:250]
    )
    if not chunks:
        return []

    q_lower = str(query or "").strip().lower()
    tokens = _tokenize_query(q_lower)

    scored: List[Tuple[float, EnterpriseDocumentChunk]] = []
    for ch in chunks:
        content_lower = (ch.content or "").lower()
        title_lower = (ch.document.title or "").lower()
        cat_lower = (ch.document.category or "").lower()

        score = 0.0
        if q_lower and len(q_lower) >= 4 and q_lower in content_lower:
            score += 8.0
        for tok in tokens:
            hits = content_lower.count(tok)
            if hits:
                score += min(hits, 4) * 1.6
            if tok in title_lower:
                score += 2.2
            if tok in cat_lower:
                score += 1.0

        # Tiny recency tie-breaker
        if score > 0:
            scored.append((score, ch))

    scored.sort(key=lambda pair: (-pair[0], pair[1].document_id, pair[1].chunk_index))

    if scored:
        chosen = [ch for _, ch in scored[:top_k]]
    else:
        # Broad/summary query fallback: return leading chunks across distinct recent ready docs
        chosen = []
        seen_docs = set()
        for ch in chunks:
            if ch.document_id not in seen_docs:
                chosen.append(ch)
                seen_docs.add(ch.document_id)
                if len(chosen) >= top_k:
                    break

    results: List[Dict[str, Any]] = []
    for ch in chosen:
        excerpt = (ch.content or "").strip()
        if len(excerpt) > 260:
            excerpt = f"{excerpt[:257].rstrip()}..."
        results.append(
            {
                "document_id": ch.document_id,
                "title": ch.document.title,
                "category": ch.document.category,
                "chunk_index": ch.chunk_index,
                "content": ch.content,
                "excerpt": excerpt,
            }
        )
    return results


def build_live_ops_snapshot(company) -> Dict[str, Any]:
    """
    Builds a compact, strictly tenant-scoped operational snapshot from live PostgreSQL records.
    """
    now = timezone.now()
    last_30d = now - timedelta(days=30)
    country = str(getattr(company, "country", "US") or "US").upper()
    currency = "£" if country == "GB" else "$"

    orders_qs = Order.objects.filter(company=company, created_at__gte=last_30d).exclude(status="cancelled")
    orders_30d = orders_qs.count()
    revenue_30d = float(orders_qs.aggregate(total=Sum("total")).get("total") or 0)

    top_items_rows = list(
        OrderItem.objects.filter(order__company=company, order__created_at__gte=last_30d)
        .exclude(order__status="cancelled")
        .values("item_name")
        .annotate(qty_sum=Sum("quantity"), rev_sum=Sum("line_total"), hits=Count("id"))
        .order_by("-rev_sum", "-qty_sum")[:5]
    )
    top_items = [
        {
            "name": row["item_name"],
            "quantity": float(row["qty_sum"] or 0),
            "revenue": round(float(row["rev_sum"] or 0), 2),
        }
        for row in top_items_rows
    ]

    low_stock_items: List[Dict[str, Any]] = []
    for item in (
        CatalogItem.objects.filter(company=company, is_available=True)
        .select_related("inventory")
        .order_by("id")[:100]
    ):
        inv = getattr(item, "inventory", None)
        if inv and not inv.is_unlimited and inv.quantity <= inv.low_stock_threshold:
            low_stock_items.append(
                {
                    "name": item.name,
                    "quantity": float(inv.quantity),
                    "threshold": float(inv.low_stock_threshold),
                }
            )
            if len(low_stock_items) >= 6:
                break

    vip_count = CustomerCRMProfile.objects.filter(company=company, segment=CustomerCRMProfile.SEGMENT_VIP).count()
    at_risk_count = CustomerCRMProfile.objects.filter(company=company, segment=CustomerCRMProfile.SEGMENT_AT_RISK).count()
    pending_followups = CustomerFollowUp.objects.filter(company=company, status=CustomerFollowUp.STATUS_PENDING).count()
    overdue_followups = CustomerFollowUp.objects.filter(
        company=company,
        status=CustomerFollowUp.STATUS_PENDING,
        due_at__lt=now,
    ).count()

    dispatch_open = DispatchTicket.objects.filter(
        company=company,
        status__in=[
            DispatchTicket.STATUS_PENDING,
            DispatchTicket.STATUS_PREPARING,
            DispatchTicket.STATUS_READY_FOR_PICKUP,
        ],
    ).count()
    dispatch_urgent = DispatchTicket.objects.filter(
        company=company,
        priority=DispatchTicket.PRIORITY_URGENT,
        status__in=[
            DispatchTicket.STATUS_PENDING,
            DispatchTicket.STATUS_PREPARING,
            DispatchTicket.STATUS_READY_FOR_PICKUP,
        ],
    ).count()

    kb_count = BusinessKnowledge.objects.filter(company=company, is_active=True).count()
    webhooks_active = DepartmentWebhook.objects.filter(company=company, is_active=True).count()
    docs_ready = list(
        EnterpriseDocument.objects.filter(company=company, status=EnterpriseDocument.STATUS_READY)
        .values("id", "title", "category", "chunk_count")[:25]
    )

    return {
        "company_name": company.name,
        "business_type": company.business_type or "general",
        "country": country,
        "currency": currency,
        "orders_30d": orders_30d,
        "revenue_30d": round(revenue_30d, 2),
        "top_items": top_items,
        "low_stock_alerts": low_stock_items,
        "crm": {
            "vip_customers": vip_count,
            "at_risk_customers": at_risk_count,
            "pending_followups": pending_followups,
            "overdue_followups": overdue_followups,
        },
        "dispatch": {
            "active_tickets": dispatch_open,
            "urgent_tickets": dispatch_urgent,
        },
        "knowledge_base_entries": kb_count,
        "active_webhooks": webhooks_active,
        "vault_documents": docs_ready,
    }


def _strip_json_fences(raw_text: str) -> str:
    txt = str(raw_text or "").strip()
    if txt.startswith("```"):
        txt = re.sub(r"^```(?:json)?\s*", "", txt, flags=re.IGNORECASE)
        txt = re.sub(r"\s*```$", "", txt)
    return txt.strip()


def call_copilot_llm(system_prompt: str, user_prompt: str) -> Optional[Dict[str, Any]]:
    """
    Calls OpenAI or Groq (whichever key is configured in Django settings) requesting JSON output.
    Returns parsed dict on success, or None if unavailable / on failure so deterministic fallback runs cleanly.
    """
    openai_key = (getattr(settings, "OPENAI_API_KEY", "") or "").strip()
    groq_key = (getattr(settings, "GROQ_API_KEY", "") or "").strip()

    if openai_key:
        try:
            from openai import OpenAI

            client = OpenAI(api_key=openai_key, timeout=25.0)
            resp = client.chat.completions.create(
                model=getattr(settings, "OPENAI_MODEL", "gpt-4o-mini") or "gpt-4o-mini",
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.2,
                response_format={"type": "json_object"},
            )
            raw = resp.choices[0].message.content or ""
            return json.loads(_strip_json_fences(raw))
        except Exception as exc:
            logger.warning(f"[Enterprise Copilot OpenAI fallback] {exc}")

    if groq_key:
        try:
            from groq import Groq

            client = Groq(api_key=groq_key, timeout=25.0)
            resp = client.chat.completions.create(
                model="llama-3.3-70b-versatile",
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.2,
                response_format={"type": "json_object"},
            )
            raw = resp.choices[0].message.content or ""
            return json.loads(_strip_json_fences(raw))
        except Exception as exc:
            logger.warning(f"[Enterprise Copilot Groq fallback] {exc}")

    return None


def _build_citations_from_retrieved(
    raw_citations: Any,
    retrieved_chunks: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    by_doc: Dict[int, Dict[str, Any]] = {}
    for ch in retrieved_chunks:
        by_doc.setdefault(ch["document_id"], ch)

    valid: List[Dict[str, Any]] = []
    seen_ids = set()
    if isinstance(raw_citations, list):
        for entry in raw_citations:
            if not isinstance(entry, dict):
                continue
            try:
                doc_id = int(entry.get("document_id"))
            except (TypeError, ValueError):
                continue
            ref = by_doc.get(doc_id)
            if not ref or doc_id in seen_ids:
                continue
            seen_ids.add(doc_id)
            excerpt = str(entry.get("excerpt") or ref["excerpt"]).strip()[:280]
            valid.append(
                {
                    "document_id": doc_id,
                    "title": ref["title"],
                    "category": ref.get("category", ""),
                    "excerpt": excerpt,
                }
            )

    if not valid and retrieved_chunks:
        for ch in retrieved_chunks[:3]:
            if ch["document_id"] in seen_ids:
                continue
            seen_ids.add(ch["document_id"])
            valid.append(
                {
                    "document_id": ch["document_id"],
                    "title": ch["title"],
                    "category": ch.get("category", ""),
                    "excerpt": ch["excerpt"],
                }
            )
    return valid


def _persist_proposed_actions(
    company,
    session: Optional[EnterpriseCopilotSession],
    raw_actions: Any,
) -> List[Dict[str, Any]]:
    if not isinstance(raw_actions, list):
        return []
    persisted: List[Dict[str, Any]] = []
    for item in raw_actions[:4]:
        if not isinstance(item, dict):
            continue
        action_type = str(item.get("action_type") or "").strip()
        if action_type not in ALLOWED_COPILOT_ACTIONS:
            continue
        title = str(item.get("title") or action_type.replace("_", " ").title()).strip()[:220]
        rationale = str(item.get("rationale") or "").strip()[:1000]
        raw_payload = item.get("payload") if isinstance(item.get("payload"), dict) else {}
        payload = normalize_action_payload(
            action_type,
            raw_payload,
            title=title,
            rationale=rationale,
        )
        log = EnterpriseCopilotActionLog.objects.create(
            company=company,
            session=session,
            action_type=action_type,
            title=title,
            rationale=rationale,
            payload=payload,
            status=EnterpriseCopilotActionLog.STATUS_PROPOSED,
        )
        persisted.append(
            {
                "action_id": log.id,
                "action_type": log.action_type,
                "title": log.title,
                "rationale": log.rationale,
                "payload": log.payload,
                "status": log.status,
            }
        )
    return persisted


def _deterministic_research_fallback(
    query: str,
    retrieved_chunks: List[Dict[str, Any]],
    snapshot: Dict[str, Any],
) -> Dict[str, Any]:
    curr = snapshot["currency"]
    lines: List[str] = []
    if retrieved_chunks:
        top_titles = []
        for ch in retrieved_chunks[:3]:
            if ch["title"] not in top_titles:
                top_titles.append(ch["title"])
        lines.append(
            f"Based on your Enterprise Document Vault ({', '.join(top_titles)}) and live {snapshot['company_name']} metrics:"
        )
        for ch in retrieved_chunks[:2]:
            lines.append(f"- [{ch['title']}] {ch['excerpt']}")
    else:
        lines.append(
            f"No matching documents were found in the vault for \"{query}\", so here is the grounded status from live {snapshot['company_name']} operations:"
        )

    lines.append(
        f"- Live 30d Ops: {snapshot['orders_30d']} orders totaling {curr}{snapshot['revenue_30d']:,.2f}; "
        f"{snapshot['dispatch']['active_tickets']} open dispatch ticket(s) ({snapshot['dispatch']['urgent_tickets']} urgent); "
        f"{snapshot['crm']['overdue_followups']} overdue / {snapshot['crm']['pending_followups']} pending CRM follow-ups."
    )
    if snapshot["low_stock_alerts"]:
        low_names = ", ".join(f"{x['name']} ({x['quantity']})" for x in snapshot["low_stock_alerts"][:3])
        lines.append(f"- Low-Stock Watchlist: {low_names}.")

    citations = [
        {
            "document_id": ch["document_id"],
            "title": ch["title"],
            "category": ch.get("category", ""),
            "excerpt": ch["excerpt"],
        }
        for ch in retrieved_chunks[:3]
    ]
    suggestions = []
    if retrieved_chunks:
        suggestions.append(f"Publish key rules from '{retrieved_chunks[0]['title']}' to your AI Agent Knowledge Base.")
    if snapshot["crm"]["overdue_followups"] > 0:
        suggestions.append(f"Clear {snapshot['crm']['overdue_followups']} overdue CRM follow-ups before end of day.")
    if snapshot["low_stock_alerts"]:
        suggestions.append(f"Restock {snapshot['low_stock_alerts'][0]['name']} via internal operations dispatch.")
    if not suggestions:
        suggestions.append("Run Strategic Analysis under Proactive Insights to review contract & ops opportunities.")

    proposed_actions: List[Dict[str, Any]] = []
    q_lower = query.lower()
    if retrieved_chunks and any(k in q_lower for k in ("policy", "sop", "contract", "kb", "knowledge", "publish", "sla")):
        proposed_actions.append(
            {
                "action_type": "add_knowledge_base_entry",
                "title": f"Save '{retrieved_chunks[0]['title']}' summary to AI Knowledge Base",
                "rationale": "Keeps customer-facing Voice & WhatsApp AI aligned with verified enterprise documentation.",
                "payload": {
                    "entry_type": "policy",
                    "title": f"Enterprise Reference: {retrieved_chunks[0]['title']}"[:190],
                    "content": retrieved_chunks[0]["content"][:900],
                },
            }
        )
    elif snapshot["low_stock_alerts"]:
        low = snapshot["low_stock_alerts"][0]
        proposed_actions.append(
            {
                "action_type": "create_dispatch_ticket",
                "title": f"Urgent replenishment alert for {low['name']}",
                "rationale": f"Stock is at {low['quantity']} (threshold {low['threshold']}).",
                "payload": {
                    "target_department": "inventory",
                    "source_department": "copilot",
                    "items_summary": f"Restock {low['name']} (current qty: {low['quantity']})",
                    "priority": "urgent",
                    "notes": "Triggered from Enterprise Copilot live inventory & vault audit.",
                },
            }
        )

    return {
        "answer": "\n".join(lines),
        "citations": citations,
        "suggestions": suggestions,
        "proposed_actions": proposed_actions,
    }


def run_grounded_research(
    company,
    query: str,
    session: Optional[EnterpriseCopilotSession],
    user,
    auto_execute: bool = False,
) -> Dict[str, Any]:
    clean_query = str(query or "").strip()
    if session is None:
        session = EnterpriseCopilotSession.objects.create(
            company=company,
            title=(clean_query[:72] + "...") if len(clean_query) > 72 else (clean_query or "Research Session"),
            created_by=user,
        )

    EnterpriseCopilotMessage.objects.create(
        session=session,
        company=company,
        role=EnterpriseCopilotMessage.ROLE_USER,
        content=clean_query,
    )

    retrieved = retrieve_relevant_chunks(company, clean_query, top_k=6)
    snapshot = build_live_ops_snapshot(company)
    history = list(
        EnterpriseCopilotMessage.objects.filter(session=session, company=company)
        .order_by("-created_at", "-id")[:6]
    )
    history_lines = [f"{m.role.upper()}: {m.content[:350]}" for m in reversed(history[:-1])]

    doc_context = "\n\n".join(
        f"[DocID={ch['document_id']} | Title={ch['title']} | Category={ch['category']}]\n{ch['content']}"
        for ch in retrieved
    ) or "(No documents uploaded in vault yet.)"

    system_prompt = (
        "You are Rides AI Enterprise Copilot for a UK/USA enterprise client.\n"
        "Strict grounding rules:\n"
        "1. Only state facts supported by the provided Document Vault excerpts or Live Operations Snapshot.\n"
        "2. Never invent numbers, clauses, prices, or policies. If something is missing, say so explicitly.\n"
        "3. Return ONLY valid JSON with keys:\n"
        '   - "answer": string (concise, executive-ready grounded answer)\n'
        '   - "citations": array of {"document_id": int, "title": str, "excerpt": str} referencing ONLY DocIDs provided\n'
        '   - "suggestions": array of 1-3 short next-step recommendations\n'
        '   - "proposed_actions": array (0-2 items) with {"action_type": str, "title": str, "rationale": str, "payload": object}.\n'
        "Required payload schemas by action_type:\n"
        '   * create_dispatch_ticket: {"target_department": str, "items_summary": str (required non-empty summary), "notes": str, "priority": "normal"|"urgent", "customer_name": str}\n'
        '   * create_crm_followup: {"title": str, "customer_name": str, "customer_phone": str, "notes": str, "due_at": ISO8601_or_empty}\n'
        '   * tag_crm_customer: {"customer_name": str, "customer_phone": str, "segment": "vip"|"wholesale"|"at_risk"|"regular", "tags": [str], "notes": str}\n'
        '   * add_knowledge_base_entry: {"entry_type": "policy"|"procedure"|"faq"|"support", "title": str, "content": str}\n'
        '   * trigger_webhook_event: {"department": str, "event_type": str, "data": object}'
    )
    user_prompt = (
        f"QUESTION: {clean_query}\n\n"
        f"RECENT SESSION CONTEXT:\n{chr(10).join(history_lines) or 'None'}\n\n"
        f"LIVE OPERATIONS SNAPSHOT:\n{json.dumps(snapshot, default=str)}\n\n"
        f"DOCUMENT VAULT EXCERPTS:\n{doc_context}"
    )

    llm_data = call_copilot_llm(system_prompt, user_prompt)
    if isinstance(llm_data, dict) and str(llm_data.get("answer") or "").strip():
        answer = str(llm_data["answer"]).strip()
        citations = _build_citations_from_retrieved(llm_data.get("citations"), retrieved)
        raw_suggestions = llm_data.get("suggestions")
        suggestions = [str(s).strip() for s in raw_suggestions if str(s).strip()][:4] if isinstance(raw_suggestions, list) else []
        raw_actions = llm_data.get("proposed_actions")
    else:
        fb = _deterministic_research_fallback(clean_query, retrieved, snapshot)
        answer = fb["answer"]
        citations = _build_citations_from_retrieved(fb["citations"], retrieved)
        suggestions = fb["suggestions"]
        raw_actions = fb["proposed_actions"]

    persisted_actions = _persist_proposed_actions(company, session, raw_actions)

    if auto_execute and persisted_actions:
        for act in persisted_actions:
            log_obj = EnterpriseCopilotActionLog.objects.filter(
                pk=act["action_id"],
                company=company,
            ).first()
            if not log_obj:
                continue
            try:
                updated_log, summary = execute_copilot_action(log_obj, user)
                act["status"] = updated_log.status
                act["result_summary"] = summary
                act["auto_executed"] = True
            except ActionExecutionError as exc:
                refreshed = EnterpriseCopilotActionLog.objects.filter(pk=log_obj.pk).first()
                act["status"] = refreshed.status if refreshed else EnterpriseCopilotActionLog.STATUS_FAILED
                act["result_summary"] = str(exc)
                act["auto_executed"] = False

    EnterpriseCopilotMessage.objects.create(
        session=session,
        company=company,
        role=EnterpriseCopilotMessage.ROLE_ASSISTANT,
        content=answer,
        citations=citations,
        proposed_actions=persisted_actions,
    )
    session.save(update_fields=["updated_at"])

    return {
        "session_id": session.id,
        "session_title": session.title,
        "answer": answer,
        "citations": citations,
        "suggestions": suggestions,
        "proposed_actions": persisted_actions,
        "auto_execute": bool(auto_execute),
        "live_metrics_summary": snapshot,
    }


def _deterministic_suggestions_fallback(
    company,
    snapshot: Dict[str, Any],
    doc_snippets: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    curr = snapshot["currency"]
    suggestions: List[Dict[str, Any]] = []

    if doc_snippets:
        top_doc = doc_snippets[0]
        suggestions.append(
            {
                "title": f"Sync '{top_doc['title']}' into Customer AI Knowledge Base",
                "priority": "high",
                "rationale": f"Uploaded {top_doc['category']} documentation contains key operational terms not yet synced automatically.",
                "source_doc": top_doc["title"],
                "recommended_action": {
                    "action_type": "add_knowledge_base_entry",
                    "title": f"Publish '{top_doc['title']}' summary to AI Knowledge Base",
                    "rationale": "Align automated customer responses with approved enterprise documentation.",
                    "payload": {
                        "entry_type": "policy",
                        "title": f"Policy Reference: {top_doc['title']}"[:190],
                        "content": top_doc["content"][:900],
                    },
                },
            }
        )

    if snapshot["low_stock_alerts"]:
        low = snapshot["low_stock_alerts"][0]
        suggestions.append(
            {
                "title": f"Replenish Low-Stock Item: {low['name']}",
                "priority": "high",
                "rationale": f"Current inventory is {low['quantity']} units (below alert threshold {low['threshold']}).",
                "source_doc": doc_snippets[0]["title"] if doc_snippets else "Live Inventory Monitor",
                "recommended_action": {
                    "action_type": "create_dispatch_ticket",
                    "title": f"Dispatch restock request for {low['name']}",
                    "rationale": "Prevent fulfillment stockouts during peak hours.",
                    "payload": {
                        "target_department": "inventory",
                        "source_department": "copilot",
                        "items_summary": f"Urgent Restock: {low['name']} (on-hand {low['quantity']})",
                        "priority": "urgent",
                        "notes": "Generated by Enterprise Copilot Proactive Insights.",
                    },
                },
            }
        )

    if snapshot["crm"]["overdue_followups"] > 0 or snapshot["crm"]["at_risk_customers"] > 0:
        suggestions.append(
            {
                "title": "Schedule Executive Retention Outreach",
                "priority": "medium",
                "rationale": (
                    f"{snapshot['crm']['overdue_followups']} overdue follow-ups and "
                    f"{snapshot['crm']['at_risk_customers']} at-risk CRM accounts detected."
                ),
                "source_doc": "Live CRM & Order Telemetry",
                "recommended_action": {
                    "action_type": "create_crm_followup",
                    "title": "Executive check-in on overdue / at-risk enterprise accounts",
                    "rationale": "Protect repeat order volume through proactive account outreach.",
                    "payload": {
                        "title": "Review overdue & at-risk CRM accounts",
                        "notes": "Prioritize highest-spend accounts with overdue follow-ups.",
                    },
                },
            }
        )

    suggestions.append(
        {
            "title": "30-Day Revenue & Channel Performance Review",
            "priority": "low" if len(suggestions) >= 2 else "medium",
            "rationale": (
                f"{snapshot['orders_30d']} orders ({curr}{snapshot['revenue_30d']:,.2f}) processed over the last 30 days "
                f"with {snapshot['dispatch']['active_tickets']} active dispatch tickets."
            ),
            "source_doc": doc_snippets[1]["title"] if len(doc_snippets) > 1 else (doc_snippets[0]["title"] if doc_snippets else "Live Operations Ledger"),
            "recommended_action": {
                "action_type": "create_dispatch_ticket",
                "title": "Queue ops leadership briefing ticket",
                "rationale": "Share 30-day throughput summary with floor leads.",
                "payload": {
                    "target_department": "management",
                    "source_department": "copilot",
                    "items_summary": f"Ops Review: {snapshot['orders_30d']} orders / {curr}{snapshot['revenue_30d']:,.2f} (30d)",
                    "priority": "normal",
                    "notes": "Proactive Enterprise Copilot summary.",
                },
            },
        }
    )

    while len(suggestions) < 3:
        suggestions.append(
            {
                "title": "Audit SLA & Dispatch Turnaround Readiness",
                "priority": "medium",
                "rationale": f"Ensure cross-department SLAs remain aligned across {snapshot['dispatch']['active_tickets']} active dispatch tickets.",
                "source_doc": doc_snippets[0]["title"] if doc_snippets else "Operations Governance",
            }
        )

    return suggestions[:5]


def run_proactive_suggestions(company, user) -> Dict[str, Any]:
    snapshot = build_live_ops_snapshot(company)
    chunks = list(
        EnterpriseDocumentChunk.objects.filter(
            company=company,
            document__status=EnterpriseDocument.STATUS_READY,
        )
        .select_related("document")
        .order_by("-document__created_at", "chunk_index")[:12]
    )
    doc_snippets: List[Dict[str, Any]] = []
    seen_docs = set()
    for ch in chunks:
        if ch.document_id in seen_docs:
            continue
        seen_docs.add(ch.document_id)
        doc_snippets.append(
            {
                "document_id": ch.document_id,
                "title": ch.document.title,
                "category": ch.document.category,
                "content": ch.content[:1000],
            }
        )
        if len(doc_snippets) >= 6:
            break

    system_prompt = (
        "You are Rides AI Enterprise Strategic Analyst for a UK/USA enterprise client.\n"
        "Analyze the uploaded vault documents and live operational metrics and return 3 to 5 prioritized actionable suggestions.\n"
        "Return ONLY valid JSON: {\"suggestions\": [{\"title\": str, \"priority\": \"high\"|\"medium\"|\"low\", "
        "\"rationale\": str, \"source_doc\": str, \"recommended_action\": {\"action_type\": str, \"title\": str, \"rationale\": str, \"payload\": object} | null}]}.\n"
        "Valid action_type schemas:\n"
        '- create_dispatch_ticket: {"target_department": str, "items_summary": str, "notes": str, "priority": "normal"|"urgent", "customer_name": str}\n'
        '- create_crm_followup: {"title": str, "customer_name": str, "customer_phone": str, "notes": str}\n'
        '- tag_crm_customer: {"customer_name": str, "customer_phone": str, "segment": "vip"|"wholesale"|"at_risk"|"regular", "tags": [str], "notes": str}\n'
        '- add_knowledge_base_entry: {"entry_type": "policy"|"procedure"|"faq", "title": str, "content": str}\n'
        '- trigger_webhook_event: {"department": str, "event_type": str, "data": object}'
    )
    user_prompt = (
        f"LIVE OPERATIONS SNAPSHOT:\n{json.dumps(snapshot, default=str)}\n\n"
        f"VAULT DOCUMENT SAMPLES:\n{json.dumps(doc_snippets, default=str)}"
    )

    llm_data = call_copilot_llm(system_prompt, user_prompt)
    raw_list = llm_data.get("suggestions") if isinstance(llm_data, dict) else None
    if not isinstance(raw_list, list) or len(raw_list) == 0:
        raw_list = _deterministic_suggestions_fallback(company, snapshot, doc_snippets)

    formatted_suggestions: List[Dict[str, Any]] = []
    for entry in raw_list[:5]:
        if not isinstance(entry, dict):
            continue
        priority = str(entry.get("priority") or "medium").strip().lower()
        if priority not in ("high", "medium", "low"):
            priority = "medium"
        rec_raw = entry.get("recommended_action")
        persisted_rec = None
        if isinstance(rec_raw, dict) and str(rec_raw.get("action_type") or "").strip() in ALLOWED_COPILOT_ACTIONS:
            persisted_list = _persist_proposed_actions(company, None, [rec_raw])
            if persisted_list:
                persisted_rec = persisted_list[0]

        formatted_suggestions.append(
            {
                "title": str(entry.get("title") or "Strategic Recommendation").strip()[:200],
                "priority": priority,
                "rationale": str(entry.get("rationale") or "").strip(),
                "source_doc": str(entry.get("source_doc") or "Live Operations").strip(),
                "recommended_action": persisted_rec,
            }
        )

    return {
        "suggestions": formatted_suggestions,
        "live_metrics_summary": snapshot,
    }
