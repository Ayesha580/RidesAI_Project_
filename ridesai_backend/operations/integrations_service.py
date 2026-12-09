"""
Live Google Sheets Auto-Sync & Multi-Department Webhook Delivery Service.

Features:
- Copy-paste Google Apps Script template (auto-creates tabs, freezes/bolds headers,
  formats phone numbers as plain text so '+92...' never triggers #ERROR!, upserts by record_key,
  and auto-resizes columns).
- HMAC-SHA256 request signing (X-Rides-Signature: sha256=<hex>, X-Rides-Event, X-Rides-Timestamp).
- Non-blocking transaction.on_commit + daemon ThreadPoolExecutor dispatch (timeout=6s),
  or synchronous dispatch for explicit "Send Test" / retry actions.
- Persistent IntegrationDeliveryLog audit trail with 1-click retry.
"""

from concurrent.futures import ThreadPoolExecutor
import hashlib
import hmac
import json
import logging
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from django.db import close_old_connections, connections, transaction
from django.utils import timezone

try:
    import requests
except ImportError:  # pragma: no cover
    requests = None
    import urllib.error
    import urllib.request

from .models import DepartmentWebhook, GoogleSheetConnection, IntegrationDeliveryLog

logger = logging.getLogger("operations.integrations")

_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="ridesai-int")
HTTP_TIMEOUT_SECONDS = 6


GOOGLE_SHEETS_SETUP_INSTRUCTIONS = [
    "Open a new or existing Google Sheet in Google Drive.",
    "In the top menu, click Extensions -> Apps Script.",
    "Delete any existing code in Code.gs and paste the copied Rides AI Apps Script.",
    "Click Deploy -> New deployment -> Select type: Web app.",
    "Set 'Execute as' to Me and 'Who has access' to Anyone, then click Deploy.",
    "Authorize the script when prompted and copy the generated Web App URL (ends with /exec).",
    "Paste that URL into 'Connect Google Sheet' here and click 'Send Test Row'.",
]


GOOGLE_APPS_SCRIPT_TEMPLATE = r"""/**
 * Rides AI — Live Google Sheets Sync Receiver
 * Auto-creates tabs, bolds/freezes headers, protects +92 phone numbers,
 * upserts rows by Record Key, and auto-resizes columns.
 */
function doPost(e) {
  var lock = LockService.getScriptLock();
  lock.waitLock(10000);
  try {
    var raw = (e && e.postData && e.postData.contents) ? e.postData.contents : "{}";
    var body = JSON.parse(raw);
    var ss = SpreadsheetApp.getActiveSpreadsheet();

    var recordType = body.record_type || (body.event_type === "customer.upserted" ? "customer" : "order");
    var sheetName = body.sheet_name || (recordType === "customer" ? "CustomerRecords" : "LiveOrders");
    var d = body.data || {};
    var sheet = ss.getSheetByName(sheetName);

    var orderHeaders = [
      "Record Key",
      "Order / Ref Code",
      "Vertical",
      "Department",
      "Customer Name",
      "Phone",
      "Status",
      "Items / Summary",
      "Total (Rs.)",
      "Notes",
      "Updated At"
    ];
    var customerHeaders = [
      "Record Key",
      "Vertical",
      "Name",
      "Phone",
      "Email",
      "Notes",
      "Updated At"
    ];
    var headers = recordType === "customer" ? customerHeaders : orderHeaders;

    if (!sheet) {
      sheet = ss.insertSheet(sheetName);
    }
    if (sheet.getLastRow() === 0) {
      sheet.appendRow(headers);
      var headerRange = sheet.getRange(1, 1, 1, headers.length);
      headerRange.setFontWeight("bold");
      headerRange.setBackground("#F8E8FA");
      headerRange.setFontColor("#292331");
      sheet.setFrozenRows(1);
    }

    function safePhoneText(val) {
      var str = String(val || "").trim();
      if (!str) return "";
      if (str.charAt(0) === "'") return str;
      return "'" + str;
    }

    function safeText(val) {
      var str = String(val === null || val === undefined ? "" : val);
      if (!str) return "";
      var first = str.charAt(0);
      if (first === "=" || first === "+" || first === "-" || first === "@") {
        return "'" + str;
      }
      return str;
    }

    var recordKey = String(d.record_key || ("rec_" + new Date().getTime()));
    var rowValues;
    var phoneColIndex;

    if (recordType === "customer") {
      rowValues = [
        recordKey,
        safeText(d.vertical || ""),
        safeText(d.name || ""),
        safePhoneText(d.phone || ""),
        safeText(d.email || ""),
        safeText(d.notes || ""),
        safeText(d.updated_at || new Date().toISOString())
      ];
      phoneColIndex = 4;
    } else {
      rowValues = [
        recordKey,
        safeText(d.order_code || ""),
        safeText(d.vertical || ""),
        safeText(d.department || ""),
        safeText(d.customer_name || ""),
        safePhoneText(d.customer_phone || ""),
        safeText(d.status || ""),
        safeText(d.items_summary || ""),
        Number(d.total_amount || 0),
        safeText(d.notes || ""),
        safeText(d.updated_at || new Date().toISOString())
      ];
      phoneColIndex = 6;
    }

    var lastRow = sheet.getLastRow();
    var targetRow = -1;
    if (lastRow > 1) {
      var keyValues = sheet.getRange(2, 1, lastRow - 1, 1).getValues();
      for (var i = 0; i < keyValues.length; i++) {
        if (String(keyValues[i][0]) === recordKey) {
          targetRow = i + 2;
          break;
        }
      }
    }

    var action = "inserted";
    if (targetRow > 1) {
      action = "updated";
      sheet.getRange(targetRow, 1, 1, rowValues.length).setValues([rowValues]);
    } else {
      sheet.appendRow(rowValues);
      targetRow = sheet.getLastRow();
    }

    sheet.getRange(targetRow, phoneColIndex).setNumberFormat("@");
    sheet.autoResizeColumns(1, headers.length);

    return ContentService
      .createTextOutput(JSON.stringify({ ok: true, action: action, sheet: sheetName, record_key: recordKey }))
      .setMimeType(ContentService.MimeType.JSON);
  } catch (err) {
    return ContentService
      .createTextOutput(JSON.stringify({ ok: false, error: String(err) }))
      .setMimeType(ContentService.MimeType.JSON);
  } finally {
    lock.releaseLock();
  }
}
"""


def compute_webhook_signature(secret: str, raw_body: bytes) -> str:
    """Computes `sha256=<hex_digest>` HMAC-SHA256 signature for webhook payloads."""
    digest = hmac.new((secret or "").encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def verify_webhook_signature(secret: str, raw_body: bytes, signature_header: str) -> bool:
    """Constant-time verification of `X-Rides-Signature` header."""
    expected = compute_webhook_signature(secret, raw_body)
    return hmac.compare_digest(expected, (signature_header or "").strip())


def has_active_integrations(company_id: Optional[int]) -> bool:
    """Fast DB existence check so vertical saves incur near-zero overhead when unused."""
    if not company_id:
        return False
    return (
        GoogleSheetConnection.objects.filter(company_id=company_id, is_active=True).exists()
        or DepartmentWebhook.objects.filter(company_id=company_id, is_active=True).exists()
    )


def _send_http_post(
    url: str,
    raw_body: bytes,
    headers: Dict[str, str],
    timeout: int = HTTP_TIMEOUT_SECONDS,
) -> Tuple[bool, Optional[int], int, str, str]:
    """Executes an outbound HTTP POST with strict timeout and returns delivery metrics."""
    started = time.monotonic()
    if requests is not None:
        try:
            resp = requests.post(url, data=raw_body, headers=headers, timeout=timeout)
            duration_ms = int((time.monotonic() - started) * 1000)
            snippet = (resp.text or "")[:500]
            ok = 200 <= resp.status_code < 300
            err = "" if ok else f"HTTP {resp.status_code}: {snippet[:200]}"
            return ok, int(resp.status_code), duration_ms, snippet, err
        except Exception as exc:
            duration_ms = int((time.monotonic() - started) * 1000)
            return False, None, duration_ms, "", str(exc)[:500]

    try:  # pragma: no cover
        req = urllib.request.Request(url, data=raw_body, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status_code = getattr(resp, "status", 200)
            body_txt = resp.read().decode("utf-8", errors="replace")[:500]
            duration_ms = int((time.monotonic() - started) * 1000)
            ok = 200 <= status_code < 300
            err = "" if ok else f"HTTP {status_code}: {body_txt[:200]}"
            return ok, int(status_code), duration_ms, body_txt, err
    except Exception as exc:
        duration_ms = int((time.monotonic() - started) * 1000)
        return False, None, duration_ms, "", str(exc)[:500]


def _serialize_json_bytes(payload: Dict[str, Any]) -> bytes:
    return json.dumps(payload, default=str, separators=(",", ":")).encode("utf-8")


def deliver_to_google_sheet(
    conn: GoogleSheetConnection,
    event_type: str,
    department: str,
    payload: Dict[str, Any],
    record_type_override: Optional[str] = None,
) -> IntegrationDeliveryLog:
    """Sends a formatted row upsert payload to a Google Apps Script Web App URL and logs it."""
    is_customer = record_type_override == "customer" or event_type == "customer.upserted"
    sheet_name = conn.customers_sheet_name if is_customer else conn.orders_sheet_name
    envelope = {
        "event_type": event_type,
        "record_type": "customer" if is_customer else "order",
        "sheet_name": sheet_name or ("CustomerRecords" if is_customer else "LiveOrders"),
        "company_id": conn.company_id,
        "data": payload,
    }
    raw_body = _serialize_json_bytes(envelope)
    headers = {
        "Content-Type": "application/json",
        "X-Rides-Event": event_type,
    }
    ok, http_status, duration_ms, snippet, err_msg = _send_http_post(conn.webhook_url, raw_body, headers)

    now = timezone.now()
    if ok:
        conn.last_synced_at = now
        conn.last_error = ""
        conn.save(update_fields=["last_synced_at", "last_error", "updated_at"])
    else:
        conn.last_error = err_msg or "Failed to sync row to Google Sheet."
        conn.save(update_fields=["last_error", "updated_at"])

    return IntegrationDeliveryLog.objects.create(
        company_id=conn.company_id,
        integration_type=IntegrationDeliveryLog.TYPE_GOOGLE_SHEET,
        target_id=conn.id,
        target_name=conn.name,
        department=department or "",
        event_type=event_type,
        target_url=conn.webhook_url,
        payload_json=envelope,
        status=IntegrationDeliveryLog.STATUS_SUCCESS if ok else IntegrationDeliveryLog.STATUS_FAILED,
        http_status=http_status,
        duration_ms=duration_ms,
        response_snippet=snippet,
        error_message=err_msg,
    )


def deliver_to_webhook(
    hook: DepartmentWebhook,
    event_type: str,
    department: str,
    payload: Dict[str, Any],
) -> IntegrationDeliveryLog:
    """Sends a signed HMAC-SHA256 webhook event to an external system and logs the attempt."""
    ts_str = timezone.now().isoformat()
    envelope = {
        "event": event_type,
        "department": department or "all",
        "company_id": hook.company_id,
        "timestamp": ts_str,
        "data": payload,
    }
    raw_body = _serialize_json_bytes(envelope)
    sig = compute_webhook_signature(hook.signing_secret, raw_body)
    headers = {
        "Content-Type": "application/json",
        "X-Rides-Signature": sig,
        "X-Rides-Event": event_type,
        "X-Rides-Timestamp": ts_str,
    }
    ok, http_status, duration_ms, snippet, err_msg = _send_http_post(hook.target_url, raw_body, headers)

    hook.last_triggered_at = timezone.now()
    hook.save(update_fields=["last_triggered_at", "updated_at"])

    return IntegrationDeliveryLog.objects.create(
        company_id=hook.company_id,
        integration_type=IntegrationDeliveryLog.TYPE_WEBHOOK,
        target_id=hook.id,
        target_name=hook.name,
        department=department or hook.department or "",
        event_type=event_type,
        target_url=hook.target_url,
        payload_json=envelope,
        status=IntegrationDeliveryLog.STATUS_SUCCESS if ok else IntegrationDeliveryLog.STATUS_FAILED,
        http_status=http_status,
        duration_ms=duration_ms,
        response_snippet=snippet,
        error_message=err_msg,
    )


def _execute_dispatch_for_company(
    company_id: int,
    event_type: str,
    department: str,
    payload: Dict[str, Any],
) -> List[IntegrationDeliveryLog]:
    """Queries matching active destinations for `company_id` and dispatches sequentially inside worker."""
    logs: List[IntegrationDeliveryLog] = []
    dept_norm = (department or "").strip().lower()
    is_customer_evt = event_type == "customer.upserted"

    sheets = GoogleSheetConnection.objects.filter(company_id=company_id, is_active=True)
    for conn in sheets:
        if is_customer_evt and not conn.sync_customers:
            continue
        if not is_customer_evt and not conn.sync_orders:
            continue
        try:
            logs.append(deliver_to_google_sheet(conn, event_type, department, payload))
        except Exception as exc:
            logger.warning(f"[Integration Sheet Error] conn={conn.id}: {exc}", exc_info=True)

    hooks = DepartmentWebhook.objects.filter(company_id=company_id, is_active=True)
    for hook in hooks:
        hook_dept = (hook.department or "all").strip().lower()
        if hook_dept not in ("all", "", dept_norm):
            continue
        allowed_events = hook.event_types or []
        if allowed_events and event_type != "integration.test" and event_type not in allowed_events:
            continue
        try:
            logs.append(deliver_to_webhook(hook, event_type, department, payload))
        except Exception as exc:
            logger.warning(f"[Integration Webhook Error] hook={hook.id}: {exc}", exc_info=True)

    return logs


def _dispatch_background_worker(
    company_id: int,
    event_type: str,
    department: str,
    payload: Dict[str, Any],
) -> None:
    is_worker_thread = threading.current_thread() is not threading.main_thread()
    if is_worker_thread:
        close_old_connections()
    try:
        _execute_dispatch_for_company(company_id, event_type, department, payload)
    except Exception as exc:
        logger.warning(f"[Integration Dispatch Error] company={company_id}: {exc}", exc_info=True)
    finally:
        if is_worker_thread:
            connections.close_all()


def enqueue_integration_dispatch(
    company_id: Optional[int],
    event_type: str,
    department: str,
    payload: Dict[str, Any],
) -> None:
    """Submits background delivery immediately (call when already inside transaction.on_commit)."""
    if not company_id or not has_active_integrations(company_id):
        return
    _EXECUTOR.submit(_dispatch_background_worker, company_id, event_type, department, payload)


def dispatch_integration_event(
    company_id: Optional[int],
    event_type: str,
    department: str,
    payload: Dict[str, Any],
    sync_mode: bool = False,
) -> List[IntegrationDeliveryLog]:
    """
    Dispatches an integration event to all matching active Google Sheets and Webhooks
    strictly scoped to `company_id`. Non-blocking via transaction.on_commit + thread pool
    unless `sync_mode=True`.
    """
    if not company_id or not has_active_integrations(company_id):
        return []

    if sync_mode:
        return _execute_dispatch_for_company(company_id, event_type, department, payload)

    transaction.on_commit(
        lambda: _EXECUTOR.submit(_dispatch_background_worker, company_id, event_type, department, payload)
    )
    return []


def retry_delivery_log(log: IntegrationDeliveryLog) -> IntegrationDeliveryLog:
    """Re-sends the exact stored payload from an IntegrationDeliveryLog and records a new attempt."""
    payload_envelope = log.payload_json if isinstance(log.payload_json, dict) else {}

    if log.integration_type == IntegrationDeliveryLog.TYPE_GOOGLE_SHEET:
        conn = (
            GoogleSheetConnection.objects.filter(company_id=log.company_id, pk=log.target_id).first()
            if log.target_id
            else None
        )
        inner_data = payload_envelope.get("data") if isinstance(payload_envelope.get("data"), dict) else payload_envelope
        rec_type = payload_envelope.get("record_type")
        if conn:
            return deliver_to_google_sheet(
                conn,
                log.event_type,
                log.department,
                inner_data,
                record_type_override=rec_type,
            )

        raw_body = _serialize_json_bytes(payload_envelope)
        headers = {"Content-Type": "application/json", "X-Rides-Event": log.event_type}
        ok, http_status, duration_ms, snippet, err_msg = _send_http_post(log.target_url, raw_body, headers)
        return IntegrationDeliveryLog.objects.create(
            company_id=log.company_id,
            integration_type=log.integration_type,
            target_id=log.target_id,
            target_name=log.target_name,
            department=log.department,
            event_type=log.event_type,
            target_url=log.target_url,
            payload_json=payload_envelope,
            status=IntegrationDeliveryLog.STATUS_SUCCESS if ok else IntegrationDeliveryLog.STATUS_FAILED,
            http_status=http_status,
            duration_ms=duration_ms,
            response_snippet=snippet,
            error_message=err_msg,
        )

    hook = (
        DepartmentWebhook.objects.filter(company_id=log.company_id, pk=log.target_id).first()
        if log.target_id
        else None
    )
    if hook:
        inner_data = payload_envelope.get("data") if isinstance(payload_envelope.get("data"), dict) else payload_envelope
        return deliver_to_webhook(hook, log.event_type, log.department or hook.department, inner_data)

    raw_body = _serialize_json_bytes(payload_envelope)
    ts_str = timezone.now().isoformat()
    headers = {
        "Content-Type": "application/json",
        "X-Rides-Event": log.event_type,
        "X-Rides-Timestamp": ts_str,
    }
    ok, http_status, duration_ms, snippet, err_msg = _send_http_post(log.target_url, raw_body, headers)
    return IntegrationDeliveryLog.objects.create(
        company_id=log.company_id,
        integration_type=log.integration_type,
        target_id=log.target_id,
        target_name=log.target_name,
        department=log.department,
        event_type=log.event_type,
        target_url=log.target_url,
        payload_json=payload_envelope,
        status=IntegrationDeliveryLog.STATUS_SUCCESS if ok else IntegrationDeliveryLog.STATUS_FAILED,
        http_status=http_status,
        duration_ms=duration_ms,
        response_snippet=snippet,
        error_message=err_msg,
    )
