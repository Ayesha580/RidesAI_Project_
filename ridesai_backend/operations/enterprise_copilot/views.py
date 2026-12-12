"""
REST API Views for UK / USA Large Client Enterprise Copilot.
Strictly isolated by company AND strictly gated behind `has_enterprise_copilot_access(company)`.
"""

import os
from typing import Any, Dict

from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from accounts.permissions import IsCompanyPaymentActive
from companies.features import has_enterprise_copilot_access, normalize_country_code
from companies.models import Company
from operations.models import (
    EnterpriseCopilotActionLog,
    EnterpriseCopilotMessage,
    EnterpriseCopilotSession,
    EnterpriseDocument,
    EnterpriseDocumentChunk,
)
from .actions import (
    ActionExecutionError,
    execute_copilot_action,
    reject_copilot_action,
    serialize_action_log,
)
from .parser import DocumentParseError, chunk_text, extract_document_text
from .rag_engine import (
    build_live_ops_snapshot,
    run_grounded_research,
    run_proactive_suggestions,
)

RESTRICTED_MESSAGE = (
    "Enterprise Copilot is restricted to approved UK (GB) and USA (US) Large Client accounts."
)


def _is_superadmin(user) -> bool:
    return bool(
        user
        and user.is_authenticated
        and (user.is_superuser or getattr(user, "role", "") == User.ROLE_SUPERADMIN)
    )


def _fresh_company(company_id: int) -> Company:
    return get_object_or_404(Company, pk=company_id)


def _resolve_copilot_company(request) -> Company:
    user = request.user
    if _is_superadmin(user):
        raw_id = request.query_params.get("company_id") or request.data.get("company_id")
        if raw_id not in (None, ""):
            try:
                cid = int(raw_id)
            except (TypeError, ValueError):
                raise ValidationError({"company_id": "company_id must be an integer."})
            comp = _fresh_company(cid)
        elif getattr(user, "company_id", None):
            comp = _fresh_company(user.company_id)
        else:
            raise ValidationError({"company_id": "SuperAdmin requests must specify company_id."})
    else:
        if not getattr(user, "company_id", None):
            raise PermissionDenied(
                {
                    "detail": RESTRICTED_MESSAGE,
                    "code": "enterprise_copilot_restricted",
                    "feature": "enterprise_copilot",
                }
            )
        comp = _fresh_company(user.company_id)

    if not has_enterprise_copilot_access(comp):
        raise PermissionDenied(
            {
                "detail": RESTRICTED_MESSAGE,
                "code": "enterprise_copilot_restricted",
                "feature": "enterprise_copilot",
                "country": normalize_country_code(comp.country),
            }
        )
    return comp


class HasEnterpriseCopilotPermission(BasePermission):
    """
    Enforces:
    1. Authenticated Owner or SuperAdmin.
    2. Active company subscription/payment (`IsCompanyPaymentActive`).
    3. `company.country in ("US", "GB")` AND Large Client / `enterprise_copilot` active.
       Otherwise returns HTTP 403 with `code: "enterprise_copilot_restricted"`.
    """

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False

        is_super = _is_superadmin(user)
        if not is_super and getattr(user, "role", "") != User.ROLE_OWNER:
            raise PermissionDenied(
                {
                    "detail": "Only business owners can access Enterprise Copilot.",
                    "code": "enterprise_copilot_restricted",
                    "feature": "enterprise_copilot",
                }
            )

        if not is_super and not IsCompanyPaymentActive().has_permission(request, view):
            return False

        if not is_super:
            comp = _fresh_company(user.company_id) if getattr(user, "company_id", None) else None
            if not has_enterprise_copilot_access(comp):
                raise PermissionDenied(
                    {
                        "detail": RESTRICTED_MESSAGE,
                        "code": "enterprise_copilot_restricted",
                        "feature": "enterprise_copilot",
                    }
                )
        return True


def _serialize_document(doc: EnterpriseDocument, include_preview: bool = True) -> Dict[str, Any]:
    data = {
        "id": doc.id,
        "title": doc.title,
        "category": doc.category,
        "file_type": doc.file_type,
        "file_size": int(doc.file_size or 0),
        "chunk_count": int(doc.chunk_count or 0),
        "status": doc.status,
        "error_message": doc.error_message,
        "uploaded_by": (
            getattr(doc.uploaded_by, "email", "") or getattr(doc.uploaded_by, "username", "")
            if doc.uploaded_by_id and getattr(doc, "uploaded_by", None)
            else ""
        ),
        "created_at": doc.created_at.isoformat() if doc.created_at else None,
    }
    if include_preview:
        text = str(doc.extracted_text or "")
        data["text_preview"] = text[:320] + ("..." if len(text) > 320 else "")
    return data


def _serialize_session(session: EnterpriseCopilotSession, include_messages: bool = False) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "id": session.id,
        "title": session.title,
        "created_at": session.created_at.isoformat() if session.created_at else None,
        "updated_at": session.updated_at.isoformat() if session.updated_at else None,
    }
    if include_messages:
        action_map = {
            a.id: a
            for a in EnterpriseCopilotActionLog.objects.filter(
                company_id=session.company_id,
                session=session,
            ).only("id", "status", "result_summary")
        }
        msgs = []
        for m in session.messages.all().order_by("created_at", "id"):
            raw_actions = m.proposed_actions if isinstance(m.proposed_actions, list) else []
            hydrated_actions = []
            for act in raw_actions:
                if not isinstance(act, dict):
                    continue
                act_copy = dict(act)
                aid = act_copy.get("action_id")
                if aid in action_map:
                    act_copy["status"] = action_map[aid].status
                    if action_map[aid].result_summary:
                        act_copy["result_summary"] = action_map[aid].result_summary
                hydrated_actions.append(act_copy)
            msgs.append(
                {
                    "id": m.id,
                    "role": m.role,
                    "content": m.content,
                    "citations": m.citations if isinstance(m.citations, list) else [],
                    "proposed_actions": hydrated_actions,
                    "created_at": m.created_at.isoformat() if m.created_at else None,
                }
            )
        out["messages"] = msgs
    return out


class EnterpriseDocumentListCreateAPIView(APIView):
    """
    GET /api/enterprise-copilot/documents/
    POST /api/enterprise-copilot/documents/
    """

    permission_classes = [IsAuthenticated, HasEnterpriseCopilotPermission]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request):
        company = _resolve_copilot_company(request)
        qs = EnterpriseDocument.objects.filter(company=company).select_related("uploaded_by")

        category = str(request.query_params.get("category") or "").strip().lower()
        if category and category != "all":
            qs = qs.filter(category=category)

        search = str(request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(Q(title__icontains=search) | Q(extracted_text__icontains=search))

        return Response(
            {
                "documents": [_serialize_document(doc) for doc in qs],
                "total": qs.count(),
            },
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        company = _resolve_copilot_company(request)
        uploaded = request.FILES.get("file")
        if not uploaded:
            return Response({"detail": "Please attach a document file (.pdf, .docx, .csv, or .txt)."}, status=400)

        raw_bytes = uploaded.read()
        filename = getattr(uploaded, "name", "document.txt") or "document.txt"
        content_type = getattr(uploaded, "content_type", "") or ""
        uploaded.seek(0)

        try:
            file_type, extracted_text = extract_document_text(raw_bytes, filename, content_type=content_type)
        except DocumentParseError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        valid_categories = {c[0] for c in EnterpriseDocument.CATEGORY_CHOICES}
        category = str(request.data.get("category") or EnterpriseDocument.CATEGORY_OTHER).strip().lower()
        if category not in valid_categories:
            category = EnterpriseDocument.CATEGORY_OTHER

        default_title = os.path.splitext(os.path.basename(filename))[0].replace("_", " ").strip() or "Enterprise Document"
        title = str(request.data.get("title") or default_title).strip()[:220]

        chunks = chunk_text(extracted_text, chunk_size=900, overlap=150)

        with transaction.atomic():
            doc = EnterpriseDocument.objects.create(
                company=company,
                title=title,
                category=category,
                file=uploaded,
                file_type=file_type,
                file_size=len(raw_bytes),
                extracted_text=extracted_text,
                chunk_count=len(chunks),
                status=EnterpriseDocument.STATUS_READY,
                uploaded_by=request.user,
            )
            EnterpriseDocumentChunk.objects.bulk_create(
                [
                    EnterpriseDocumentChunk(
                        document=doc,
                        company=company,
                        chunk_index=item["chunk_index"],
                        content=item["content"],
                        metadata=item["metadata"],
                    )
                    for item in chunks
                ]
            )

        return Response(_serialize_document(doc), status=status.HTTP_201_CREATED)


class EnterpriseDocumentDetailAPIView(APIView):
    """
    GET /api/enterprise-copilot/documents/<int:doc_id>/
    DELETE /api/enterprise-copilot/documents/<int:doc_id>/
    """

    permission_classes = [IsAuthenticated, HasEnterpriseCopilotPermission]

    def get(self, request, doc_id):
        company = _resolve_copilot_company(request)
        doc = get_object_or_404(EnterpriseDocument, pk=doc_id, company=company)
        payload = _serialize_document(doc)
        payload["extracted_text"] = doc.extracted_text
        return Response(payload, status=status.HTTP_200_OK)

    def delete(self, request, doc_id):
        company = _resolve_copilot_company(request)
        doc = get_object_or_404(EnterpriseDocument, pk=doc_id, company=company)
        stored_file = doc.file
        doc.delete()
        if stored_file:
            try:
                stored_file.delete(save=False)
            except Exception:
                pass
        return Response({"deleted": True, "id": doc_id}, status=status.HTTP_200_OK)


class EnterpriseCopilotSessionListAPIView(APIView):
    """GET /api/enterprise-copilot/sessions/"""

    permission_classes = [IsAuthenticated, HasEnterpriseCopilotPermission]

    def get(self, request):
        company = _resolve_copilot_company(request)
        sessions = EnterpriseCopilotSession.objects.filter(company=company).order_by("-updated_at", "-id")[:25]
        return Response(
            {"sessions": [_serialize_session(s, include_messages=False) for s in sessions]},
            status=status.HTTP_200_OK,
        )


class EnterpriseCopilotSessionDetailAPIView(APIView):
    """GET / DELETE /api/enterprise-copilot/sessions/<int:session_id>/"""

    permission_classes = [IsAuthenticated, HasEnterpriseCopilotPermission]

    def get(self, request, session_id):
        company = _resolve_copilot_company(request)
        session = get_object_or_404(EnterpriseCopilotSession, pk=session_id, company=company)
        return Response(_serialize_session(session, include_messages=True), status=status.HTTP_200_OK)

    def delete(self, request, session_id):
        company = _resolve_copilot_company(request)
        session = get_object_or_404(EnterpriseCopilotSession, pk=session_id, company=company)
        session.delete()
        return Response({"deleted": True, "id": session_id}, status=status.HTTP_200_OK)


class EnterpriseCopilotResearchAPIView(APIView):
    """POST /api/enterprise-copilot/research/"""

    permission_classes = [IsAuthenticated, HasEnterpriseCopilotPermission]

    def post(self, request):
        company = _resolve_copilot_company(request)
        query = str(request.data.get("query") or "").strip()
        if not query:
            return Response({"detail": "Please enter a research question or prompt."}, status=400)

        session = None
        raw_sid = request.data.get("session_id")
        if raw_sid not in (None, ""):
            try:
                sid = int(raw_sid)
            except (TypeError, ValueError):
                return Response({"detail": "session_id must be an integer."}, status=400)
            session = get_object_or_404(EnterpriseCopilotSession, pk=sid, company=company)

        raw_auto = request.data.get("auto_execute", False)
        if isinstance(raw_auto, str):
            auto_execute = raw_auto.strip().lower() in ("true", "1", "yes", "on")
        else:
            auto_execute = bool(raw_auto)

        result = run_grounded_research(
            company=company,
            query=query,
            session=session,
            user=request.user,
            auto_execute=auto_execute,
        )
        return Response(result, status=status.HTTP_200_OK)


class EnterpriseCopilotSuggestionsAPIView(APIView):
    """GET / POST /api/enterprise-copilot/suggestions/"""

    permission_classes = [IsAuthenticated, HasEnterpriseCopilotPermission]

    def get(self, request):
        company = _resolve_copilot_company(request)
        return Response(
            {"live_metrics_summary": build_live_ops_snapshot(company)},
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        company = _resolve_copilot_company(request)
        result = run_proactive_suggestions(company=company, user=request.user)
        return Response(result, status=status.HTTP_200_OK)


class EnterpriseCopilotActionListAPIView(APIView):
    """GET /api/enterprise-copilot/actions/"""

    permission_classes = [IsAuthenticated, HasEnterpriseCopilotPermission]

    def get(self, request):
        company = _resolve_copilot_company(request)
        qs = EnterpriseCopilotActionLog.objects.filter(company=company).select_related("executed_by")
        st = str(request.query_params.get("status") or "").strip().lower()
        if st and st != "all":
            qs = qs.filter(status=st)
        return Response(
            {"actions": [serialize_action_log(a) for a in qs[:60]]},
            status=status.HTTP_200_OK,
        )


class EnterpriseCopilotActionExecuteAPIView(APIView):
    """POST /api/enterprise-copilot/actions/<int:action_id>/execute/"""

    permission_classes = [IsAuthenticated, HasEnterpriseCopilotPermission]

    def post(self, request, action_id):
        company = _resolve_copilot_company(request)
        action_log = get_object_or_404(EnterpriseCopilotActionLog, pk=action_id, company=company)
        try:
            updated, summary = execute_copilot_action(action_log, request.user)
        except ActionExecutionError as exc:
            return Response(
                {
                    "detail": str(exc),
                    "action": serialize_action_log(
                        EnterpriseCopilotActionLog.objects.get(pk=action_log.pk)
                    ),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(
            {
                "ok": True,
                "summary": summary,
                "action": serialize_action_log(updated),
            },
            status=status.HTTP_200_OK,
        )


class EnterpriseCopilotActionRejectAPIView(APIView):
    """POST /api/enterprise-copilot/actions/<int:action_id>/reject/"""

    permission_classes = [IsAuthenticated, HasEnterpriseCopilotPermission]

    def post(self, request, action_id):
        company = _resolve_copilot_company(request)
        action_log = get_object_or_404(EnterpriseCopilotActionLog, pk=action_id, company=company)
        reason = str(request.data.get("reason") or "").strip() if isinstance(request.data, dict) else ""
        try:
            updated = reject_copilot_action(action_log, request.user, reason=reason)
        except ActionExecutionError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            {
                "ok": True,
                "action": serialize_action_log(updated),
            },
            status=status.HTTP_200_OK,
        )
