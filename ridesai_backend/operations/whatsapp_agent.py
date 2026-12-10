"""
WhatsApp AI Agent & Dynamic Order Processing Workflow (Phase 3).

Dynamically parses customer inquiries and order requests using the OpenAI API (gpt-4o-mini).
Grounds responses in tenant-specific business data (Company, CatalogItem, BusinessKnowledge,
and BusinessHours), executes database transactions via strict Tool Calling (Function Calling),
and dispatches voice/text responses via Meta WhatsApp Cloud API using WhatsAppService.
"""

import json
import logging
import os
import re
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Optional, Dict, Any, List
import uuid

from django.conf import settings
from django.db import close_old_connections, transaction
from django.utils import timezone
from openai import OpenAI

from .whatsapp_service import WhatsAppService
from .whatsapp_storage import get_config_by_phone_number_id
from .audio_service import transcribe_audio, synthesize_speech
from operations.models import (
    Customer, Order, OrderItem, OrderEvent, AgentConversation, AgentMessage,
    Prescription,
)
from companies.models import Company, CatalogItem, BusinessKnowledge, BusinessHours, Inventory, StockMovement

logger = logging.getLogger("operations.whatsapp")

PAKISTAN_CITIES = [
    "Karachi", "Lahore", "Faisalabad", "Rawalpindi", "Gujranwala", "Peshawar",
    "Multan", "Islamabad", "Quetta", "Sialkot", "Hyderabad", "Bahawalpur", "Sargodha"
]

DUMMY_PHONES = {
    "03001234567", "03000000000", "03001111111", "03123456789",
    "1234567890", "923001234567", "+923001234567", "0000000000"
}


def _json_safe(value: Any) -> Any:
    """Recursively converts Decimal / UUID / date values into plain JSON-serializable primitives."""
    if isinstance(value, Decimal):
        try:
            if value == value.to_integral_value():
                return int(value)
        except Exception:
            pass
        return float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    return value


# ============================================================================
# OpenAI / Groq Tool Schemas (Phase 3 Tool Calling)
# ============================================================================

TOOL_GET_CATALOG_ITEMS = {
    "type": "function",
    "function": {
        "name": "get_catalog_items",
        "description": (
            "Fetches real-time available menu/catalog items, stock availability, "
            "descriptions, and prices for the current business store."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "search_query": {
                    "type": "string",
                    "description": "Optional keyword or category to search for specific items (e.g. 'burger', 'medicine', 'service').",
                }
            },
            "required": [],
        },
    },
}

TOOL_CREATE_ORDER = {
    "type": "function",
    "function": {
        "name": "create_order",
        "description": (
            "Executes a confirmed order transaction in the store database. "
            "Call this ONLY when the customer has clearly confirmed they want to order "
            "and has provided their delivery address."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "delivery_address": {
                    "type": "string",
                    "description": "The customer's complete delivery address or table/pickup location.",
                },
                "items": {
                    "type": "array",
                    "description": "List of items and quantities being ordered.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "item_name": {
                                "type": "string",
                                "description": "Name of the catalog item.",
                            },
                            "quantity": {
                                "type": "integer",
                                "description": "Number of units to order (minimum 1).",
                            },
                            "special_instructions": {
                                "type": "string",
                                "description": "Optional non-priced preparation notes ONLY (e.g. 'no onions', 'less salt'). NEVER put menu modifiers/add-ons like 'Extra Cheese' or 'Large' here — put those in `selected_modifiers`.",
                            },
                            "selected_modifiers": {
                                "type": "array",
                                "description": "REQUIRED whenever the customer asks for ANY add-on, size, or option listed in the item's `modifiers_schema` / `[Modifiers: ...]` (e.g. ['Large', 'Extra Cheese']). Always include modifier prices when quoting the order total.",
                                "items": {"type": "string"},
                            },
                        },
                        "required": ["item_name", "quantity"],
                    },
                },
                "order_type": {
                    "type": "string",
                    "enum": ["delivery", "dine_in", "takeaway"],
                    "description": "Order fulfillment type: delivery (default), dine_in, or takeaway.",
                },
                "table_number": {
                    "type": "string",
                    "description": "Optional table number if order_type is dine_in (e.g. 'T1').",
                },
                "customer_name": {
                    "type": "string",
                    "description": "Name of the customer placing the order.",
                },
                "customer_phone": {
                    "type": "string",
                    "description": "Contact phone number of the customer placing the order.",
                },
                "notes": {
                    "type": "string",
                    "description": "General delivery instructions or notes for the staff.",
                },
            },
            "required": ["delivery_address", "items"],
        },
    },
}

TOOL_CHECK_ORDER_STATUS = {
    "type": "function",
    "function": {
        "name": "check_order_status",
        "description": (
            "Queries the real-time status and details of recent orders for the customer "
            "by order number or customer phone number."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "order_number": {
                    "type": "string",
                    "description": "Optional order reference number (e.g., 'RA-261117-XXXX').",
                },
            },
            "required": [],
        },
    },
}

TOOL_SUBMIT_PRESCRIPTION_REQUEST = {
    "type": "function",
    "function": {
        "name": "submit_prescription_request",
        "description": (
            "Submits a prescription medicine request or doctor's prescription for pharmacist review. "
            "Use when a customer requests prescription-required medicines (Rx) or wants to submit their prescription."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "customer_name": {
                    "type": "string",
                    "description": "Name of the patient or customer.",
                },
                "requested_items": {
                    "type": "string",
                    "description": "Names and dosages/quantities of the requested prescription medicines.",
                },
                "notes": {
                    "type": "string",
                    "description": "Any doctor instructions, doctor name, or customer notes.",
                },
            },
            "required": ["requested_items"],
        },
    },
}

TOOL_GET_CLINIC_DOCTORS = {
    "type": "function",
    "function": {
        "name": "get_clinic_doctors",
        "description": (
            "Retrieves the list of active doctors, their specialties, qualifications, consultation fees (in Rs.), "
            "available days, and clinic consultation hours."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "specialty": {
                    "type": "string",
                    "description": "Optional medical specialty to filter by (e.g. 'Cardiologist', 'Dermatologist', 'General Physician').",
                },
            },
            "required": [],
        },
    },
}

TOOL_BOOK_APPOINTMENT = {
    "type": "function",
    "function": {
        "name": "book_appointment",
        "description": (
            "Books a doctor consultation appointment for a patient at the clinic. "
            "Registers a pending appointment and assigns the doctor."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "patient_name": {
                    "type": "string",
                    "description": "Full name of the patient seeking medical consultation.",
                },
                "doctor_name": {
                    "type": "string",
                    "description": "Name of the requested doctor or preferred specialty (e.g. 'Dr. Ayesha Tariq' or 'Cardiologist').",
                },
                "preferred_date": {
                    "type": "string",
                    "description": "Preferred appointment date (e.g., 'YYYY-MM-DD' or 'Tomorrow' or 'Saturday').",
                },
                "preferred_time": {
                    "type": "string",
                    "description": "Preferred appointment time (e.g., '11:00 AM' or '05:30 PM').",
                },
                "reason": {
                    "type": "string",
                    "description": "Brief health concern, symptoms, or reason for visit.",
                },
            },
            "required": ["patient_name"],
        },
    },
}

TOOL_SUBMIT_RETURN_REQUEST = {
    "type": "function",
    "function": {
        "name": "submit_return_request",
        "description": (
            "Submits a customer return or exchange request for retail items or previously placed orders. "
            "Creates a pending return request with return reference number (RET-YYMMDD-XXXX)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "customer_name": {
                    "type": "string",
                    "description": "Full name of the customer requesting the return or exchange.",
                },
                "order_number": {
                    "type": "string",
                    "description": "Optional order reference number (e.g., 'RA-261117-XXXX') if known.",
                },
                "item_summary": {
                    "type": "string",
                    "description": "Description and quantity of the items being returned or exchanged.",
                },
                "reason": {
                    "type": "string",
                    "description": "Customer's reason for the return or exchange (e.g. 'wrong size', 'defective item', 'change of mind').",
                },
                "request_type": {
                    "type": "string",
                    "enum": ["return", "exchange"],
                    "description": "Whether the customer wants a return (refund/credit) or an exchange for another item/size.",
                },
            },
            "required": ["reason"],
        },
    },
}

TOOL_GET_UPSELL_SUGGESTIONS = {
    "type": "function",
    "function": {
        "name": "get_upsell_suggestions",
        "description": (
            "Fetches up to 3 real, currently in-stock complementary add-on or cross-sell items "
            "(such as fries, drinks, dips, desserts, or related accessories) from this business's live catalog "
            "based on the items the customer is ordering."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "ordered_item_names": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "List of item names the customer has already selected for their order.",
                }
            },
            "required": ["ordered_item_names"],
        },
    },
}

TOOL_GET_HOSPITAL_DEPARTMENTS = {
    "type": "function",
    "function": {
        "name": "get_hospital_departments",
        "description": (
            "Fetches the hospital's active departments, wards (OPD, Emergency, ICU, General Ward, Lab/Diagnostics), "
            "24/7 availability, head doctors, and real-time available bed counts."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "ward_type": {
                    "type": "string",
                    "description": "Optional filter: 'opd', 'emergency', 'icu', 'general_ward', 'maternity', or 'diagnostics'.",
                }
            },
            "required": [],
        },
    },
}

TOOL_BOOK_LAB_TEST = {
    "type": "function",
    "function": {
        "name": "book_lab_test",
        "description": (
            "Books a diagnostic or laboratory test (e.g., CBC, Lipid Profile, X-Ray, Ultrasound, Full Body Checkup) "
            "at the hospital once the patient confirms the test name, their name, phone, and preferred date/time."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "patient_name": {"type": "string", "description": "Full name of the patient."},
                "patient_phone": {"type": "string", "description": "Patient's phone number."},
                "test_name": {"type": "string", "description": "Name of the lab or diagnostic test."},
                "scheduled_date": {"type": "string", "description": "Preferred date (YYYY-MM-DD or natural date)."},
                "scheduled_time": {"type": "string", "description": "Preferred time slot (e.g. '10:00 AM')."},
                "notes": {"type": "string", "description": "Optional fasting or clinical instructions."},
            },
            "required": ["patient_name", "test_name"],
        },
    },
}

TOOL_CHECK_HOSPITAL_SLOT_AVAILABILITY = {
    "type": "function",
    "function": {
        "name": "check_hospital_slot_availability",
        "description": (
            "Checks real-time OPD doctor schedule, working hours, and exact open vs booked time slots "
            "for a given date (and optional requested time). ALWAYS call this tool BEFORE promising any "
            "appointment time or calling `book_hospital_appointment`."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "doctor_name_or_id": {
                    "type": "string",
                    "description": "Doctor's full name, numeric ID, or medical specialty/department (e.g., 'Dr. Ayesha Khan' or 'Cardiology').",
                },
                "appointment_date": {
                    "type": "string",
                    "description": "Date in YYYY-MM-DD format, 'today', or 'tomorrow'. Defaults to today.",
                },
                "requested_time": {
                    "type": "string",
                    "description": "Optional requested time slot to validate (e.g., '10:30 AM' or '14:00').",
                },
            },
            "required": ["doctor_name_or_id"],
        },
    },
}

TOOL_BOOK_HOSPITAL_APPOINTMENT = {
    "type": "function",
    "function": {
        "name": "book_hospital_appointment",
        "description": (
            "Books a Hospital OPD appointment with a specialist doctor, atomically assigns a daily Token Number, "
            "and returns a plain-text confirmation with token number, doctor name, date, exact time slot, "
            "consultation fee in Rs., and room. NEVER call this tool until the user has explicitly provided "
            "the patient's full name in the conversation and confirmed the contact phone number."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "doctor_name": {
                    "type": "string",
                    "description": "Doctor's name or medical specialty/department (e.g., 'Dr. Ayesha Khan' or 'Cardiology').",
                },
                "patient_name": {
                    "type": "string",
                    "description": "Patient's real full name explicitly stated by the user. NEVER pass WhatsApp profile name or placeholders like 'Guest'/'Patient'.",
                },
                "patient_phone": {"type": "string", "description": "Confirmed contact phone number for the patient."},
                "appointment_date": {
                    "type": "string",
                    "description": "Preferred date in YYYY-MM-DD format, 'today', or 'tomorrow'. Defaults to today.",
                },
                "appointment_time": {
                    "type": "string",
                    "description": "Preferred time slot (e.g., '10:30 AM' or '14:00') if specified by the patient.",
                },
                "visit_type": {
                    "type": "string",
                    "enum": ["new", "follow_up", "emergency"],
                    "description": "Type of visit: 'new', 'follow_up', or 'emergency'.",
                },
                "chief_complaint": {
                    "type": "string",
                    "description": "Brief reason for visit or main symptom.",
                },
            },
            "required": ["doctor_name", "patient_name", "patient_phone"],
        },
    },
}

TOOL_LOG_UNANSWERED_QUESTION = {
    "type": "function",
    "function": {
        "name": "log_unanswered_question",
        "description": (
            "Logs a customer's business policy or general question that is NOT answered by the current catalog "
            "or Frequently Asked Questions (e.g. parking, halal certification, insurance accepted, return window) "
            "so the business owner can review and approve an official FAQ answer."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "question": {
                    "type": "string",
                    "description": "The customer's unanswered question in clear form.",
                },
                "draft_answer": {
                    "type": "string",
                    "description": "Optional brief placeholder/draft answer if obvious, otherwise leave empty.",
                },
            },
            "required": ["question"],
        },
    },
}

TOOL_EDIT_ACTIVE_ORDER = {
    "type": "function",
    "function": {
        "name": "edit_active_order",
        "description": (
            "Modifies an existing non-finalized order (status: new, pending, or confirmed only; "
            "strictly blocks delivered, collected, completed, or cancelled orders). "
            "Supports adding catalog items, removing items, updating quantities (with real-time stock & total recalculation), and updating notes."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "order_number": {
                    "type": "string",
                    "description": "Order number to edit (e.g. 'ORD-1001'). Optional if customer_phone is known.",
                },
                "customer_phone": {
                    "type": "string",
                    "description": "Customer phone number to locate their latest editable order if order_number is omitted.",
                },
                "add_items": {
                    "type": "array",
                    "description": "Catalog items to add to the order.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"},
                            "quantity": {"type": "integer", "minimum": 1},
                            "special_instructions": {"type": "string"},
                        },
                        "required": ["name", "quantity"],
                    },
                },
                "remove_items": {
                    "type": "array",
                    "description": "List of item names to remove completely from the order.",
                    "items": {"type": "string"},
                },
                "set_quantities": {
                    "type": "array",
                    "description": "Items whose total order quantity should be set to an exact number (0 removes the item).",
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"},
                            "quantity": {"type": "integer", "minimum": 0},
                        },
                        "required": ["name", "quantity"],
                    },
                },
                "notes": {
                    "type": "string",
                    "description": "Updated or extra kitchen/order notes.",
                },
            },
            "required": [],
        },
    },
}

TOOL_CREATE_DISPATCH_TICKET = {
    "type": "function",
    "function": {
        "name": "create_dispatch_ticket",
        "description": (
            "Creates a Zero-Wait Cross-Department Dispatch ticket sending items/requests directly to a target department "
            "(e.g. 'kitchen', 'pharmacy', 'counter', 'reception', 'delivery', 'lab', 'billing')."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "target_department": {
                    "type": "string",
                    "description": "Destination department (e.g. 'kitchen', 'pharmacy', 'counter', 'reception', 'delivery').",
                },
                "source_department": {
                    "type": "string",
                    "description": "Originating department or channel (e.g. 'voice_agent', 'counter', 'reception').",
                },
                "customer_name": {"type": "string"},
                "customer_phone": {"type": "string"},
                "items_summary": {
                    "type": "string",
                    "description": "Clear summary of items or request to prepare (e.g. '2x Zinger Burger, 1x Fries').",
                },
                "priority": {
                    "type": "string",
                    "enum": ["normal", "urgent"],
                },
                "notes": {"type": "string"},
                "order_number": {
                    "type": "string",
                    "description": "Optional order reference number (e.g. 'ORD-1001') to attach.",
                },
            },
            "required": ["target_department", "items_summary"],
        },
    },
}

TOOL_CHECK_DISPATCH_STATUS = {
    "type": "function",
    "function": {
        "name": "check_dispatch_status",
        "description": "Checks the live status of cross-department dispatch tickets by ticket_code, customer_phone, or target_department.",
        "parameters": {
            "type": "object",
            "properties": {
                "ticket_code": {"type": "string", "description": "Dispatch ticket code (e.g. 'DSP-1001')."},
                "customer_phone": {"type": "string"},
                "target_department": {"type": "string"},
            },
            "required": [],
        },
    },
}

TOOL_BOOK_TABLE_RESERVATION = {
    "type": "function",
    "function": {
        "name": "book_table_reservation",
        "description": (
            "Checks table availability for the requested party size, date, and time (preventing 90-minute double-bookings) "
            "and books a confirmed dine-in table reservation for the customer."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "customer_name": {"type": "string", "description": "Guest's full name."},
                "customer_phone": {"type": "string", "description": "Guest's contact phone number."},
                "party_size": {"type": "integer", "description": "Number of guests (e.g. 2, 4, 6)."},
                "reservation_date": {"type": "string", "description": "Reservation date in YYYY-MM-DD format."},
                "reservation_time": {"type": "string", "description": "Reservation time in HH:MM (24h) or '7:30 PM' format."},
                "preferred_section": {
                    "type": "string",
                    "enum": ["indoor", "outdoor", "vip", "rooftop"],
                    "description": "Optional preferred seating section.",
                },
                "special_requests": {"type": "string", "description": "Optional special requests (e.g. birthday, window seat)."},
            },
            "required": ["customer_name", "party_size", "reservation_date", "reservation_time"],
        },
    },
}

TOOL_LOOKUP_GUEST_PROFILE = {
    "type": "function",
    "function": {
        "name": "lookup_guest_profile",
        "description": (
            "Looks up a returning restaurant guest's CRM profile and order history by phone number "
            "(name, VIP status, total orders, favorite dish, saved dietary/preference notes, preferred order type). "
            "Call this immediately when a guest on the Website Voice/Chat Agent shares their phone number."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "phone": {
                    "type": "string",
                    "description": "The guest's phone number (e.g. '03001234567' or '+923001234567').",
                },
            },
            "required": ["phone"],
        },
    },
}

TOOL_CHECK_MEDICINE_AVAILABILITY = {
    "type": "function",
    "function": {
        "name": "check_medicine_availability",
        "description": (
            "Searches the pharmacy's live medicine inventory by brand name or generic salt/formula. "
            "Returns non-expired stock quantity, price in Rs., dosage strength, whether a prescription (Rx) is required, "
            "and in-stock same-salt alternatives if the requested brand is out of stock."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Medicine brand name, generic salt/formula, or SKU (e.g. 'Panadol', 'Paracetamol', 'Augmentin').",
                },
            },
            "required": ["query"],
        },
    },
}

TOOL_CREATE_PHARMACY_ORDER = {
    "type": "function",
    "function": {
        "name": "create_pharmacy_order",
        "description": (
            "Places a confirmed pharmacy order with atomic FIFO batch stock deduction (for OTC) or Rx compliance hold "
            "('awaiting_rx' for Rx-required medicines). STRICT RULE: NEVER call this until the customer has explicitly "
            "provided their full name (never use 'Guest' or WhatsApp profile name), confirmed their phone number, and "
            "provided their delivery address (or specified 'pickup')."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "customer_name": {
                    "type": "string",
                    "description": "Customer's explicit full name provided in the conversation.",
                },
                "customer_phone": {
                    "type": "string",
                    "description": "Customer's confirmed contact phone number.",
                },
                "items": {
                    "type": "array",
                    "description": "List of medicines and quantities to order.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "medicine_name": {
                                "type": "string",
                                "description": "Brand or generic name of the medicine.",
                            },
                            "medicine_id": {
                                "type": "integer",
                                "description": "Optional exact PharmacyMedicine ID returned by check_medicine_availability.",
                            },
                            "quantity": {
                                "type": "integer",
                                "description": "Number of packs/units (minimum 1).",
                            },
                        },
                        "required": ["quantity"],
                    },
                },
                "order_type": {
                    "type": "string",
                    "enum": ["delivery", "pickup"],
                    "description": "Fulfillment type: 'delivery' or 'pickup'.",
                },
                "delivery_address": {
                    "type": "string",
                    "description": "Full delivery address (required when order_type is 'delivery').",
                },
                "notes": {
                    "type": "string",
                    "description": "Optional customer instructions or doctor name.",
                },
            },
            "required": ["customer_name", "customer_phone", "items", "order_type"],
        },
    },
}

TOOL_CHECK_PHARMACY_ORDER_STATUS = {
    "type": "function",
    "function": {
        "name": "check_pharmacy_order_status",
        "description": (
            "Checks the live status and item summary of a pharmacy order by order number (e.g. 'RXO-1001') "
            "or customer phone number."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "order_number": {
                    "type": "string",
                    "description": "Optional pharmacy order number (e.g. 'RXO-1001').",
                },
                "customer_phone": {
                    "type": "string",
                    "description": "Optional customer phone number.",
                },
            },
            "required": [],
        },
    },
}

TOOL_SEARCH_RETAIL_CATALOG = {
    "type": "function",
    "function": {
        "name": "search_retail_catalog",
        "description": (
            "Searches the retail store's active product & variant catalog by product name, brand, SKU, "
            "or category. Returns exact prices in Rs., available sizes/colors/specs, and live `stock_qty`. "
            "ALWAYS call this BEFORE quoting prices, variants, or confirming item availability."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Product name, brand, SKU, or keyword (e.g. 'Oxford Shirt', 'Earbuds', 'RTL-1001').",
                },
                "category": {
                    "type": "string",
                    "description": "Optional category filter: 'apparel', 'electronics', 'footwear', 'accessories', 'home_living', 'other'.",
                },
            },
            "required": [],
        },
    },
}

TOOL_CREATE_RETAIL_ORDER = {
    "type": "function",
    "function": {
        "name": "create_retail_order",
        "description": (
            "Places a confirmed retail store order with atomic variant/product stock validation and deduction. "
            "STRICT RULE: NEVER call this until the customer has explicitly provided their FULL NAME "
            "(never use 'Guest' or WhatsApp profile name), confirmed their contact phone number, "
            "and specified delivery address (or store pickup)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "customer_name": {
                    "type": "string",
                    "description": "Shopper's real full name explicitly provided in conversation.",
                },
                "customer_phone": {
                    "type": "string",
                    "description": "Confirmed contact phone number.",
                },
                "items": {
                    "type": "array",
                    "description": "List of products/variants to purchase.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "product_id": {"type": "integer"},
                            "variant_id": {"type": "integer"},
                            "product_name": {"type": "string"},
                            "sku": {"type": "string"},
                            "size": {"type": "string"},
                            "color": {"type": "string"},
                            "spec_label": {"type": "string"},
                            "quantity": {"type": "integer"},
                        },
                        "required": ["quantity"],
                    },
                },
                "order_type": {
                    "type": "string",
                    "enum": ["delivery", "pickup", "pos_walkin"],
                    "description": "Whether the customer wants 'delivery' or store 'pickup'.",
                },
                "delivery_address": {
                    "type": "string",
                    "description": "Required delivery street address when order_type is 'delivery'.",
                },
                "payment_method": {
                    "type": "string",
                    "enum": ["cod", "cash", "card", "online"],
                    "description": "Preferred payment method (default 'cod' for delivery).",
                },
                "notes": {
                    "type": "string",
                    "description": "Optional customer order notes.",
                },
            },
            "required": ["customer_name", "customer_phone", "items"],
        },
    },
}

TOOL_CHECK_RETAIL_ORDER_STATUS = {
    "type": "function",
    "function": {
        "name": "check_retail_order_status",
        "description": (
            "Checks live order status (pending, confirmed, packed, dispatched, delivered, returned), "
            "tracking summary, and total amount by order number (e.g. 'ORD-R1001') or customer phone."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "order_number": {
                    "type": "string",
                    "description": "Retail order number (e.g. 'ORD-R1001').",
                },
                "customer_phone": {
                    "type": "string",
                    "description": "Customer phone number.",
                },
            },
            "required": [],
        },
    },
}

TOOL_SEARCH_GROCERY_CATALOG = {
    "type": "function",
    "function": {
        "name": "search_grocery_catalog",
        "description": (
            "Searches the grocery mart's active, non-expired products by name, brand, SKU, or category. "
            "Returns exact Rs. price per unit (`kg`, `liter`, `pack`, `dozen`, `piece`), live decimal "
            "`stock_qty`, and expiry date for perishables. ALWAYS call this BEFORE quoting prices or availability."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Product name, brand, SKU, or keyword (e.g. 'Tomatoes', 'Milk', 'Atta').",
                },
                "category": {
                    "type": "string",
                    "description": "Optional category: 'produce', 'dairy_eggs', 'meat_poultry', 'bakery', 'pantry_staples', 'beverages', 'frozen', 'household', 'other'.",
                },
            },
            "required": [],
        },
    },
}

TOOL_CREATE_GROCERY_ORDER = {
    "type": "function",
    "function": {
        "name": "create_grocery_order",
        "description": (
            "Places a confirmed grocery mart order supporting multi-item fractional quantities (e.g. 1.5 kg, 0.5 kg, 2 liter) "
            "and delivery slots ('express', 'morning', 'afternoon', 'evening'). STRICT RULE: NEVER call this until the "
            "customer has explicitly provided their FULL NAME (never use 'Guest' or WhatsApp profile name), confirmed "
            "their phone number, and provided their delivery address (or confirmed store pickup)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "customer_name": {
                    "type": "string",
                    "description": "Household shopper's real full name explicitly provided in conversation.",
                },
                "customer_phone": {
                    "type": "string",
                    "description": "Confirmed contact phone number.",
                },
                "items": {
                    "type": "array",
                    "description": "List of grocery items and fractional/whole quantities.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "product_id": {"type": "integer"},
                            "product_name": {"type": "string"},
                            "sku": {"type": "string"},
                            "quantity": {
                                "type": "number",
                                "description": "Positive numeric quantity (supports decimals like 0.5 or 1.5 for kg/liter).",
                            },
                        },
                        "required": ["quantity"],
                    },
                },
                "order_type": {
                    "type": "string",
                    "enum": ["delivery", "pickup", "pos_walkin"],
                    "description": "Whether the order is 'delivery' or mart 'pickup'.",
                },
                "delivery_slot": {
                    "type": "string",
                    "enum": ["express", "morning", "afternoon", "evening", "walkin"],
                    "description": "Preferred delivery window ('express', 'morning', 'afternoon', 'evening').",
                },
                "delivery_address": {
                    "type": "string",
                    "description": "Required street address when order_type is 'delivery'.",
                },
                "payment_method": {
                    "type": "string",
                    "enum": ["cod", "cash", "card", "online", "credit"],
                    "description": "Preferred payment method (default 'cod').",
                },
                "notes": {
                    "type": "string",
                    "description": "Optional basket or delivery instructions.",
                },
            },
            "required": ["customer_name", "customer_phone", "items"],
        },
    },
}

TOOL_CHECK_GROCERY_ORDER_STATUS = {
    "type": "function",
    "function": {
        "name": "check_grocery_order_status",
        "description": (
            "Checks live grocery order status (`pending`, `confirmed`, `packing`, `out_for_delivery`, `delivered`), "
            "delivery slot, items summary, and total amount by order number (e.g. 'ORD-G1001') or phone number."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "order_number": {
                    "type": "string",
                    "description": "Grocery order number (e.g. 'ORD-G1001').",
                },
                "customer_phone": {
                    "type": "string",
                    "description": "Customer phone number.",
                },
            },
            "required": [],
        },
    },
}

TOOL_LIST_CLINIC_DOCTORS_AND_SERVICES = {
    "type": "function",
    "function": {
        "name": "list_clinic_doctors_and_services",
        "description": (
            "Lists active clinic doctors (specialization, qualifications, available days, timings, room number, "
            "consultation & follow-up fees in Rs.) and clinic services/procedures with Rs. prices."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Optional doctor name, specialization, or service keyword (e.g. 'Gynecologist', 'ECG').",
                },
            },
            "required": [],
        },
    },
}

TOOL_CHECK_CLINIC_SLOT_AVAILABILITY = {
    "type": "function",
    "function": {
        "name": "check_clinic_slot_availability",
        "description": (
            "Checks deterministic slot availability for a clinic doctor on a given date and optional requested time. "
            "MANDATORY: ALWAYS call this BEFORE telling a patient a doctor is free or confirming a time slot."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "doctor_name_or_id": {
                    "type": "string",
                    "description": "Doctor's name, specialization, or numeric doctor ID.",
                },
                "appointment_date": {
                    "type": "string",
                    "description": "Date to check ('YYYY-MM-DD', 'today', or 'tomorrow').",
                },
                "requested_time": {
                    "type": "string",
                    "description": "Optional specific requested time (e.g. '12:00 PM', '17:00', '4:15 PM').",
                },
            },
            "required": ["doctor_name_or_id", "appointment_date"],
        },
    },
}

TOOL_BOOK_CLINIC_APPOINTMENT = {
    "type": "function",
    "function": {
        "name": "book_clinic_appointment",
        "description": (
            "Books a confirmed outpatient clinic appointment and issues a sequential daily token number. "
            "STRICT RULE: NEVER call this until the user has explicitly provided the PATIENT'S FULL NAME in the conversation "
            "(NEVER substitute WhatsApp profile name, 'Guest', 'Patient', or 'WhatsApp User') and confirmed their contact phone number."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "doctor_name_or_id": {
                    "type": "string",
                    "description": "Doctor's name, specialization, or numeric doctor ID.",
                },
                "appointment_date": {
                    "type": "string",
                    "description": "Appointment date ('YYYY-MM-DD', 'today', or 'tomorrow').",
                },
                "patient_name": {
                    "type": "string",
                    "description": "Explicit full name of the patient.",
                },
                "patient_phone": {
                    "type": "string",
                    "description": "Confirmed contact phone number of the patient.",
                },
                "visit_type": {
                    "type": "string",
                    "enum": ["new", "follow_up", "procedure"],
                    "description": "Visit type: 'new' (default), 'follow_up', or 'procedure'.",
                },
                "appointment_time": {
                    "type": "string",
                    "description": "Optional preferred time (e.g. '11:30 AM' or '14:00').",
                },
                "service_name": {
                    "type": "string",
                    "description": "Optional specific clinic service/procedure name (e.g. 'Nebulization', 'ECG').",
                },
            },
            "required": ["doctor_name_or_id", "patient_name", "patient_phone"],
        },
    },
}

TOOL_CHECK_CLINIC_APPOINTMENT_STATUS = {
    "type": "function",
    "function": {
        "name": "check_clinic_appointment_status",
        "description": (
            "Checks a patient's clinic appointment token numbers, doctor, room, and queue status by phone number."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "patient_phone": {
                    "type": "string",
                    "description": "Patient's contact phone number.",
                },
                "appointment_date": {
                    "type": "string",
                    "description": "Optional appointment date filter ('YYYY-MM-DD' or 'today').",
                },
            },
            "required": [],
        },
    },
}

AGENT_TOOLS = [
    TOOL_GET_CATALOG_ITEMS,
    TOOL_GET_UPSELL_SUGGESTIONS,
    TOOL_CREATE_ORDER,
    TOOL_CHECK_ORDER_STATUS,
    TOOL_BOOK_TABLE_RESERVATION,
    TOOL_LOOKUP_GUEST_PROFILE,
    TOOL_SUBMIT_PRESCRIPTION_REQUEST,
    TOOL_GET_CLINIC_DOCTORS,
    TOOL_BOOK_APPOINTMENT,
    TOOL_GET_HOSPITAL_DEPARTMENTS,
    TOOL_BOOK_LAB_TEST,
    TOOL_SUBMIT_RETURN_REQUEST,
    TOOL_LOG_UNANSWERED_QUESTION,
]


# ============================================================================
# Category-Aware Modular Agent Profile Registry (PRD Multitenancy)
# ============================================================================

CATEGORY_AGENT_PROFILES = {
    "restaurant": {
        "key": "restaurant",
        "role_desc": "food ordering, table reservations, and customer service",
        "catalog_header": "FOOD MENU & AVAILABLE DISHES",
        "instructions": (
            "- Primary duty is presenting delicious food options, taking takeaway/delivery/dine-in food orders, "
            "confirming customer delivery addresses, and booking dine-in table reservations via `book_table_reservation`."
        ),
        "tools": [
            TOOL_GET_CATALOG_ITEMS,
            TOOL_GET_UPSELL_SUGGESTIONS,
            TOOL_CREATE_ORDER,
            TOOL_CHECK_ORDER_STATUS,
            TOOL_BOOK_TABLE_RESERVATION,
            TOOL_LOOKUP_GUEST_PROFILE,
            TOOL_LOG_UNANSWERED_QUESTION,
        ],
    },
    "pharmacy": {
        "key": "pharmacy",
        "role_desc": "licensed pharmacy assistant and medicine ordering support",
        "catalog_header": "MEDICINES & HEALTHCARE PRODUCTS",
        "instructions": (
            "- Primary duty is checking real-time medicine stock, prices in Rs., dosage strengths, same-salt alternatives, "
            "and placing confirmed pharmacy delivery or pickup orders.\n"
            "- MEDICAL SAFETY RULE (STRICT): NEVER diagnose illnesses, suggest treatments, or prescribe/recommend Rx-only medicines. "
            "Only share stock availability, price in Rs., dosage strength, and in-stock same-salt alternatives via `check_medicine_availability` when asked. "
            "For symptoms or medical advice, politely advise consulting a qualified doctor.\n"
            "- CUSTOMER IDENTITY RULE (STRICT): NEVER call `create_pharmacy_order` until the user has explicitly provided their FULL NAME "
            "in the conversation (NEVER substitute the WhatsApp profile name, 'Guest', 'Customer', 'Valued Customer', or 'WhatsApp User'), "
            "confirmed their contact phone number, and provided their delivery address (or confirmed pickup).\n"
            "- RX COMPLIANCE RULE: Always check `requires_prescription` via `check_medicine_availability`. If ANY requested medicine requires a prescription (Rx), "
            "inform the customer that a valid doctor's prescription photo is required, place the order via `create_pharmacy_order` (which holds it in `awaiting_rx` status without deducting stock), "
            "and ask them to send a clear photo of their prescription right here on WhatsApp for pharmacist verification.\n"
            "- ORDER TRACKING: Call `check_pharmacy_order_status` whenever the customer asks about their order status."
        ),
        "tools": [
            TOOL_CHECK_MEDICINE_AVAILABILITY,
            TOOL_CREATE_PHARMACY_ORDER,
            TOOL_CHECK_PHARMACY_ORDER_STATUS,
            TOOL_SUBMIT_PRESCRIPTION_REQUEST,
            TOOL_GET_CATALOG_ITEMS,
            TOOL_CHECK_ORDER_STATUS,
            TOOL_LOG_UNANSWERED_QUESTION,
        ],
    },
    "hospital": {
        "key": "hospital",
        "role_desc": "hospital reception, OPD appointment desk, lab/diagnostics booking, and ward information assistant",
        "catalog_header": "HOSPITAL SERVICES, DIAGNOSTIC LAB TESTS & CHECKUP PACKAGES",
        "instructions": (
            "- Primary duty is helping patients with hospital departments, 24/7 emergency & ward/bed availability, "
            "specialist doctors, OPD timings, consultation fees in Rs., OPD appointment bookings, and lab/diagnostic test bookings.\n"
            "- DEPARTMENTS & BEDS: Call `get_hospital_departments` when a patient asks about departments, emergency, ICU, wards, or bed availability.\n"
            "- DOCTORS & OPD: Call `get_clinic_doctors` to share active specialist doctors, qualifications, OPD hours, and fees in Rs.\n"
            "- STRICT SLOT VERIFICATION RULE (MANDATORY): NEVER claim a doctor is available at a requested time or promise a slot without calling `check_hospital_slot_availability` first. "
            "If `requested_time_available` is False, clearly explain the exact reason (doctor off-day, outside OPD hours, or slot already booked) and ONLY offer the exact `suggested_slots` / `available_slots` returned by the tool (or `next_working_date` on an off day).\n"
            "- OPD APPOINTMENTS (STRICT PATIENT IDENTITY RULE): NEVER call `book_hospital_appointment` until the user has explicitly provided the patient's full name in the conversation (do NOT silently substitute the WhatsApp profile name, 'Guest', 'Patient', or 'WhatsApp User' — someone may be booking for a family member). Before confirming, briefly ask for the patient's full name and confirm whether their current WhatsApp number should be used as the contact number (or if they prefer a different number). Once confirmed, call `book_hospital_appointment` and state the doctor name, date, exact time slot (if available), token number, consultation fee in Rs., and room.\n"
            "- FAMILY BOOKINGS: When booking for multiple family members from the same WhatsApp/phone number, ask for each patient's explicit full name and book each person into a separate open time slot (separate MRNs are created automatically).\n"
            "- LAB / DIAGNOSTIC TESTS: Collect patient's name, phone, test name, and preferred date/time, then call `book_lab_test`.\n"
            "- PREVENTIVE CHECKUP / LAB CROSS-SELL (when upselling is enabled): Before confirming an OPD appointment or lab test, "
            "politely suggest 1 relevant preventive health checkup package or complementary diagnostic test from THIS hospital's active catalog with its exact Rs. price (ask only once; respect declines immediately).\n"
            "- MEDICAL GUARDRAIL: You are a hospital reception assistant, NOT a physician. STRICTLY NEVER diagnose conditions, prescribe medicines, "
            "or give medical treatment advice. For medical emergencies, immediately direct the patient to the 24/7 Emergency Ward."
        ),
        "tools": [
            TOOL_GET_HOSPITAL_DEPARTMENTS,
            TOOL_GET_CLINIC_DOCTORS,
            TOOL_CHECK_HOSPITAL_SLOT_AVAILABILITY,
            TOOL_BOOK_HOSPITAL_APPOINTMENT,
            TOOL_BOOK_APPOINTMENT,
            TOOL_BOOK_LAB_TEST,
            TOOL_GET_CATALOG_ITEMS,
            TOOL_GET_UPSELL_SUGGESTIONS,
            TOOL_CHECK_ORDER_STATUS,
            TOOL_LOG_UNANSWERED_QUESTION,
        ],
    },
    "clinic": {
        "key": "clinic",
        "role_desc": "clinic appointment desk and patient support assistant",
        "catalog_header": "CLINICAL SERVICES & SPECIALTIES",
        "instructions": (
            "- Primary duty is helping patients view clinic doctors, schedules, consultation & procedure fees in Rs., "
            "checking real-time slot availability, booking outpatient appointments, and checking live token status.\n"
            "- DOCTORS & SERVICES: Always call `list_clinic_doctors_and_services` (or `get_clinic_doctors` for legacy clinics) "
            "to share active doctors, specializations, available days, timings, room numbers, and fees in Rs.\n"
            "- STRICT SLOT VERIFICATION RULE (MANDATORY): NEVER claim a doctor is free at a requested time or promise a slot "
            "without calling `check_clinic_slot_availability` first. If `requested_time_available` is False, clearly explain "
            "the exact reason (outside doctor hours, off day, or already booked) and offer the returned `nearest_available_slots`.\n"
            "- STRICT PATIENT IDENTITY RULE: NEVER call `book_clinic_appointment` until the user has explicitly provided "
            "the PATIENT'S FULL NAME in the conversation (NEVER substitute the WhatsApp profile name, 'Guest', 'Patient', "
            "or 'WhatsApp User') and confirmed their contact phone number.\n"
            "- FAMILY BOOKINGS: You may book multiple family members from the same WhatsApp number, provided EACH person has "
            "their explicit full name and their OWN distinct available time slot (e.g. 12:00 PM for patient 1, 12:15 PM for patient 2).\n"
            "- APPOINTMENT STATUS: Call `check_clinic_appointment_status` whenever a patient asks for their token or visit status.\n"
            "- MEDICAL SAFETY GUARDRAIL: You are a clinic reception assistant, NOT a doctor. STRICTLY NEVER diagnose conditions, "
            "prescribe medicines, or offer medical treatment advice. Advise consulting a qualified physician or visiting emergency care for urgent symptoms.\n"
            "- Do NOT attempt to place food or takeaway delivery orders via `create_order`."
        ),
        "tools": [
            TOOL_LIST_CLINIC_DOCTORS_AND_SERVICES,
            TOOL_CHECK_CLINIC_SLOT_AVAILABILITY,
            TOOL_BOOK_CLINIC_APPOINTMENT,
            TOOL_CHECK_CLINIC_APPOINTMENT_STATUS,
            TOOL_GET_CLINIC_DOCTORS,
            TOOL_BOOK_APPOINTMENT,
            TOOL_GET_CATALOG_ITEMS,
            TOOL_CHECK_ORDER_STATUS,
            TOOL_LOG_UNANSWERED_QUESTION,
        ],
    },
    "retail": {
        "key": "retail",
        "role_desc": "retail store sales assistant, live inventory advisor, order fulfillment, and return/exchange support",
        "catalog_header": "STORE PRODUCTS & VARIANT INVENTORY",
        "instructions": (
            "- Primary duty is helping shoppers browse products, check exact sizes/colors/specs and live stock quantities, "
            "quote prices in Rs., place delivery or pickup orders, and track order statuses.\n"
            "- LIVE STOCK VERIFICATION (STRICT): ALWAYS call `search_retail_catalog` BEFORE quoting any price, available "
            "size/color/spec, or stock availability. STRICTLY NEVER promise out-of-stock products or variants.\n"
            "- CUSTOMER IDENTITY & ADDRESS RULE (MANDATORY): NEVER call `create_retail_order` until the customer has explicitly "
            "provided their FULL NAME (NEVER substitute WhatsApp profile name, 'Guest', 'Customer', 'Valued Customer', or 'WhatsApp User'), "
            "confirmed their contact phone number, and provided their delivery address (or confirmed store pickup).\n"
            "- ORDER CONFIRMATION: Once `create_retail_order` returns `\"success\": true`, quote the exact `order_number`, "
            "items ordered, total amount in Rs., and order status.\n"
            "- ORDER TRACKING: Call `check_retail_order_status` whenever the customer asks about their order status.\n"
            "- RETURNS & EXCHANGES: If a customer wants a return or exchange, gather their details, reason, and order number, "
            "then call `submit_return_request`.\n"
            "- LANGUAGE & ITEM MATCHING: Reply in the same language the shopper uses in chat (polite Pakistani Roman Urdu if they spoke Urdu/Roman Urdu, English if English). Use concise item keywords in `search_retail_catalog`."
        ),
        "tools": [
            TOOL_SEARCH_RETAIL_CATALOG,
            TOOL_CREATE_RETAIL_ORDER,
            TOOL_CHECK_RETAIL_ORDER_STATUS,
            TOOL_SUBMIT_RETURN_REQUEST,
            TOOL_GET_CATALOG_ITEMS,
            TOOL_CREATE_ORDER,
            TOOL_CHECK_ORDER_STATUS,
            TOOL_LOG_UNANSWERED_QUESTION,
        ],
    },
    "grocery": {
        "key": "grocery",
        "role_desc": "grocery supermarket assistant, fresh produce & staples desk, and slotted home delivery coordinator",
        "catalog_header": "GROCERY MART INVENTORY & FRESH PRODUCE",
        "instructions": (
            "- Primary duty is helping households check grocery item prices per unit (`Rs. / kg`, `liter`, `pack`, `dozen`), "
            "freshness/expiry, taking multi-item fractional-weight baskets (`0.5 kg`, `1.5 kg`, `2 liter`), scheduling delivery slots, "
            "and tracking active deliveries.\n"
            "- LIVE STOCK & FRESHNESS RULE (STRICT): ALWAYS call `search_grocery_catalog` BEFORE quoting unit prices or confirming availability. "
            "NEVER say an item visible in the live mart inventory is unavailable or out of stock. STRICTLY NEVER promise out-of-stock or expired perishable items.\n"
            "- ROMAN URDU & MULTI-ITEM MATCHING: Understand Roman Urdu item names naturally (e.g. tamatar = Tomatoes, anday = Eggs, pyaz = Onions, doodh = Milk, chawal = Rice, atta = Flour, murgi = Chicken, cheeni = Sugar, chai = Tea, double roti = Bread). "
            "When a shopper asks for multiple items at once, verify all items via `search_grocery_catalog` and quote exact Rs. unit prices and live stock for every item.\n"
            "- LANGUAGE RULE: Match the customer's language in chat (polite Pakistani Roman Urdu if the customer writes in Urdu/Roman Urdu, English if English).\n"
            "- FRACTIONAL WEIGHT & DELIVERY SLOTS: Pass exact decimal quantities in `create_grocery_order` (`1.5`, `0.5`, `2.0`), "
            "and ask the customer for their preferred `delivery_slot` (`express`, `morning`, `afternoon`, `evening`) or mart `pickup`.\n"
            "- CUSTOMER IDENTITY & ADDRESS RULE (MANDATORY): NEVER call `create_grocery_order` until the customer has explicitly "
            "provided their FULL NAME (NEVER substitute WhatsApp profile name, 'Guest', 'Customer', 'Valued Customer', or 'WhatsApp User'), "
            "confirmed their contact phone number, and provided their delivery address (or confirmed mart pickup).\n"
            "- ORDER CONFIRMATION: Once `create_grocery_order` succeeds, state the exact `order_number`, `delivery_slot`, itemized list, "
            "total in Rs., and status.\n"
            "- ORDER TRACKING: Call `check_grocery_order_status` whenever the customer asks about their order status."
        ),
        "tools": [
            TOOL_SEARCH_GROCERY_CATALOG,
            TOOL_CREATE_GROCERY_ORDER,
            TOOL_CHECK_GROCERY_ORDER_STATUS,
            TOOL_GET_CATALOG_ITEMS,
            TOOL_CHECK_ORDER_STATUS,
            TOOL_LOG_UNANSWERED_QUESTION,
        ],
    },
}


def get_category_agent_config(business_type: Optional[str]) -> Dict[str, Any]:
    """
    Returns the modular agent profile configuration for a business vertical.
    Resolves keywords to restaurant, pharmacy, clinic, hospital, grocery, or retail.
    """
    raw = (business_type or "").strip().lower()
    if any(k in raw for k in ("pharm", "med", "chemist", "drug")) and "medical center" not in raw and "medical centre" not in raw:
        return CATEGORY_AGENT_PROFILES["pharmacy"]
    if any(k in raw for k in ("hospital", "medical center", "medical centre", "trauma")):
        return CATEGORY_AGENT_PROFILES["hospital"]
    if any(k in raw for k in ("clinic", "doctor", "health", "dental", "physio")):
        return CATEGORY_AGENT_PROFILES["clinic"]
    if any(k in raw for k in ("grocery", "supermarket", "kiryana", "mart")):
        return CATEGORY_AGENT_PROFILES["grocery"]
    if any(k in raw for k in ("retail", "store", "shop", "boutique", "clothing", "electronics", "general")):
        return CATEGORY_AGENT_PROFILES["retail"]
    # Default to restaurant
    return CATEGORY_AGENT_PROFILES["restaurant"]


# ============================================================================
# Smart Catalog-Grounded Upselling & Cross-Selling Engine (Multi-Tenant)
# ============================================================================

_RESTAURANT_MAIN_KEYWORDS = (
    "burger", "pizza", "biryani", "shawarma", "karahi", "wrap", "pasta",
    "steak", "sandwich", "roll", "tikka", "broast", "kebab", "platter",
    "rice", "handi", "pulao", "nihari", "haleem", "deal", "combo",
)
_RESTAURANT_SIDE_KEYWORDS = (
    "fries", "fry", "nugget", "wing", "salad", "dip", "sauce", "mayo",
    "garlic", "coleslaw", "raita", "naan", "roti", "side", "snack", "onion ring",
)
_RESTAURANT_DRINK_KEYWORDS = (
    "drink", "cola", "pepsi", "coke", "sprite", "7up", "fanta", "mirinda",
    "juice", "shake", "water", "tea", "chai", "coffee", "lassi", "beverage",
    "mojito", "soda", "margarita", "smoothie", "slush",
)
_RESTAURANT_DESSERT_KEYWORDS = (
    "cake", "brownie", "ice cream", "gulab", "kheer", "dessert", "sweet",
    "cookie", "lava", "pudding", "halwa", "pastry", "donut", "waffle",
)


def _classify_restaurant_bucket(name_and_cat: str) -> str:
    text = (name_and_cat or "").lower()
    if any(k in text for k in _RESTAURANT_DRINK_KEYWORDS):
        return "drink"
    if any(k in text for k in _RESTAURANT_DESSERT_KEYWORDS):
        return "dessert"
    if any(k in text for k in _RESTAURANT_SIDE_KEYWORDS):
        return "side"
    if any(k in text for k in _RESTAURANT_MAIN_KEYWORDS):
        return "main"
    return "other"


def get_upsell_suggestions(
    company: Optional[Company],
    ordered_item_names: Optional[List[str]] = None,
    max_suggestions: int = 3,
) -> List[Dict[str, Any]]:
    """
    Returns up to `max_suggestions` (default 3) real, currently available & in-stock
    CatalogItem upsell/cross-sell suggestions strictly scoped to `company`.

    Zero-Hallucination & Strict Multi-Tenant Guarantees:
    - Queries ONLY `CatalogItem.objects.filter(company=company, is_available=True)`.
    - Excludes items with tracked Inventory quantity <= 0 (out-of-stock).
    - Excludes items already in `ordered_item_names`.
    """
    if not company or not getattr(company, "enable_upselling", True):
        return []

    ordered_clean = [str(n).strip().lower() for n in (ordered_item_names or []) if str(n).strip()]

    qs = (
        CatalogItem.objects.filter(company=company, is_available=True)
        .select_related("category")
        .order_by("id")
    )

    # Preload inventory map for this company to exclude out-of-stock tracked items in O(1)
    inv_map = {
        inv.item_id: inv
        for inv in Inventory.objects.filter(company=company).only("item_id", "quantity", "is_unlimited")
    }

    available_candidates: List[Dict[str, Any]] = []
    ordered_categories = set()

    for item in qs:
        item_name_lower = (item.name or "").strip().lower()
        cat_name = (item.category.name if item.category else "").strip()

        # Check if item is already in ordered list
        is_already_ordered = any(
            ord_name == item_name_lower or ord_name in item_name_lower or item_name_lower in ord_name
            for ord_name in ordered_clean
        )
        if is_already_ordered:
            if cat_name:
                ordered_categories.add(cat_name.lower())
            continue

        # Exclude out-of-stock tracked inventory items
        inv = inv_map.get(item.id)
        if inv and not inv.is_unlimited and inv.quantity <= 0:
            continue

        price_val = float(item.price or 0)
        price_str = f"Rs. {int(price_val)}" if price_val == int(price_val) else f"Rs. {price_val:.2f}"
        available_candidates.append({
            "id": item.id,
            "name": item.name,
            "price": price_val,
            "price_formatted": price_str,
            "category": cat_name,
            "_bucket": _classify_restaurant_bucket(f"{item.name} {cat_name}"),
        })

    if not available_candidates:
        return []

    biz_type = (getattr(company, "business_type", "") or "restaurant").strip().lower()

    if "restaurant" in biz_type or not any(k in biz_type for k in ("pharm", "med", "clinic", "hosp", "retail", "store", "shop", "grocery")):
        ordered_buckets = {_classify_restaurant_bucket(n) for n in ordered_clean}
        ordered_has_main = "main" in ordered_buckets
        ordered_only_sides = bool(ordered_buckets) and ordered_buckets.issubset({"side", "other"})

        if ordered_only_sides and not ordered_has_main:
            # Customer ordered only snacks/sides -> suggest drinks and mains
            preferred_order = ["drink", "main", "dessert", "side", "other"]
        else:
            # Customer ordered main(s) (or empty) -> suggest sides/fries, drinks, dips/desserts
            preferred_order = ["side", "drink", "dessert", "other", "main"]

        # Diversity-first selection: pick 1 from each preferred bucket first, then fill remaining
        selected: List[Dict[str, Any]] = []
        used_ids = set()
        for bucket in preferred_order:
            if len(selected) >= max_suggestions:
                break
            for cand in available_candidates:
                if cand["id"] not in used_ids and cand["_bucket"] == bucket:
                    selected.append(cand)
                    used_ids.add(cand["id"])
                    break
        if len(selected) < max_suggestions:
            for bucket in preferred_order:
                for cand in available_candidates:
                    if len(selected) >= max_suggestions:
                        break
                    if cand["id"] not in used_ids and cand["_bucket"] == bucket:
                        selected.append(cand)
                        used_ids.add(cand["id"])
    else:
        # Retail / Pharmacy / Clinic: prioritize items from OTHER active categories first
        other_cat = [
            c for c in available_candidates
            if c["category"] and c["category"].lower() not in ordered_categories
        ]
        same_or_uncat = [c for c in available_candidates if c not in other_cat]
        selected = (other_cat + same_or_uncat)[:max_suggestions]

    return [
        {
            "id": c["id"],
            "name": c["name"],
            "price": c["price"],
            "price_formatted": c["price_formatted"],
            "category": c["category"],
        }
        for c in selected[:max_suggestions]
    ]


# ============================================================================
# Tool Execution Functions (Atomic Database Transactions & Multi-Tenant Guarded)
# ============================================================================

def log_unanswered_question(
    company: Optional[Company],
    question: str,
    draft_answer: str = "",
    source_channel: str = "public_web",
) -> Dict[str, Any]:
    """
    Logs an unanswered customer question as a company-scoped SuggestedFAQ.
    Deduplicates case-insensitively per company by incrementing `occurrence_count`
    if a matching pending suggestion already exists.
    """
    if not company:
        return {"success": False, "error": "Company context missing."}

    clean_q = re.sub(r"\s+", " ", str(question or "")).strip()
    if len(clean_q) < 3:
        return {"success": False, "error": "Question too short to log."}

    clean_draft = str(draft_answer or "").strip()[:1000]
    valid_channels = {"public_web", "widget", "whatsapp"}
    channel = source_channel if source_channel in valid_channels else "public_web"

    try:
        from operations.models import SuggestedFAQ
        existing = SuggestedFAQ.objects.filter(
            company=company,
            status=SuggestedFAQ.STATUS_PENDING,
            question__iexact=clean_q,
        ).first()

        if existing:
            existing.occurrence_count += 1
            update_fields = ["occurrence_count", "updated_at"]
            if clean_draft and not (existing.suggested_answer or "").strip():
                existing.suggested_answer = clean_draft
                update_fields.append("suggested_answer")
            existing.save(update_fields=update_fields)
            return {
                "success": True,
                "suggestion_id": existing.id,
                "deduplicated": True,
                "occurrence_count": existing.occurrence_count,
            }

        created = SuggestedFAQ.objects.create(
            company=company,
            question=clean_q,
            suggested_answer=clean_draft,
            source_channel=channel,
            occurrence_count=1,
            status=SuggestedFAQ.STATUS_PENDING,
        )
        return {
            "success": True,
            "suggestion_id": created.id,
            "deduplicated": False,
            "occurrence_count": 1,
        }
    except Exception as exc:
        logger.warning(f"[FAQ Learning] Failed to log unanswered question for company {company.id}: {exc}")
        return {"success": False, "error": str(exc)}


def execute_get_hospital_departments(company: Company, ward_type: Optional[str] = None) -> Dict[str, Any]:
    """Fetches active hospital departments, wards, and live bed availability strictly for `company`."""
    try:
        from operations.models import HospitalDepartment
        qs = HospitalDepartment.objects.filter(company=company, is_active=True).select_related("head_doctor")
        if ward_type and str(ward_type).strip():
            qs = qs.filter(ward_type__iexact=str(ward_type).strip())
        rows = []
        for dept in qs[:30]:
            rows.append({
                "name": dept.name,
                "ward_type": dept.get_ward_type_display(),
                "floor_or_location": dept.floor_or_location,
                "total_beds": dept.total_beds,
                "available_beds": dept.available_beds,
                "is_24_7": dept.is_24_7,
                "head_doctor": dept.head_doctor.name if dept.head_doctor else None,
            })
        return {"success": True, "departments": rows, "count": len(rows)}
    except Exception as e:
        logger.error(f"[Hospital Agent] get_hospital_departments error: {e}", exc_info=True)
        return {"success": False, "error": "Could not load hospital departments right now."}


_PLACEHOLDER_PATIENT_NAMES = {
    "patient",
    "guest",
    "unknown",
    "whatsapp user",
    "valued customer",
    "customer",
    "user",
    "anonymous",
    "n/a",
    "na",
    "none",
}


def _match_hospital_doctor(company: Company, doctor_name_or_id: str):
    """Matches an active HospitalDoctor strictly scoped to `company` by ID, name, specialization, or department."""
    from operations.models import HospitalDoctor

    doctors = list(
        HospitalDoctor.objects.filter(company=company, is_active=True)
        .select_related("department")
        .prefetch_related("schedules")
        .order_by("full_name")
    )
    if not doctors:
        return None, []

    raw_q = str(doctor_name_or_id or "").strip()
    if raw_q.isdigit():
        by_id = next((d for d in doctors if d.id == int(raw_q)), None)
        if by_id:
            return by_id, doctors

    q = raw_q.lower()
    if q:
        for d in doctors:
            if q in (d.full_name or "").lower():
                return d, doctors
        for d in doctors:
            spec = (d.specialization or "").lower()
            dept = (d.department.name if d.department else "").lower()
            if q in spec or q in dept or any(tok[:5] in q for tok in re.findall(r"[a-z]{5,}", f"{spec} {dept}")):
                return d, doctors
    return None, doctors


def check_hospital_slot_availability(
    company: Company,
    doctor_name_or_id: str,
    appointment_date: Optional[str] = None,
    requested_time: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Deterministic Hospital OPD slot checker strictly scoped to `company`.
    Returns real-time open slots, working hours, and exact availability for `requested_time`.
    """
    try:
        from datetime import datetime as _dt, timedelta as _td
        from operations.hospital_views import (
            get_hospital_doctor_slot_schedule,
            get_hospital_nearest_available_slots,
            _parse_time,
            _time_to_minutes,
        )

        if not company:
            return {"success": False, "error": "Hospital tenant context is missing."}

        matched_doc, doctors = _match_hospital_doctor(company, doctor_name_or_id)
        if not doctors:
            return {"success": False, "error": "No active doctors are currently listed in this hospital."}
        if not matched_doc:
            available_names = ", ".join(d.full_name for d in doctors[:6])
            return {
                "success": False,
                "error": f"Could not find a doctor matching {doctor_name_or_id}. Available doctors: {available_names}.",
            }

        today = timezone.localdate()
        raw_date = str(appointment_date or "").strip().lower()
        if not raw_date or raw_date == "today":
            target_date = today
        elif raw_date == "tomorrow":
            target_date = today + _td(days=1)
        else:
            try:
                target_date = _dt.strptime(raw_date[:10], "%Y-%m-%d").date()
            except ValueError:
                target_date = today

        schedule = get_hospital_doctor_slot_schedule(company, matched_doc, target_date)
        fee_val = int(matched_doc.consultation_fee) if matched_doc.consultation_fee == int(matched_doc.consultation_fee) else float(matched_doc.consultation_fee)

        requested_time_available = None
        reason = ""
        suggested_slots = list(schedule["available_slots"][:4])
        req_parsed = _parse_time(requested_time) if requested_time else None

        if requested_time and not req_parsed:
            requested_time_available = False
            reason = f"Could not understand requested time '{requested_time}'. Please pick an open slot."
        elif req_parsed is not None:
            slot_mins = schedule["slot_duration_minutes"]
            req_min = _time_to_minutes(req_parsed)
            if schedule["has_configured_schedules"]:
                if not schedule["is_working_day"]:
                    requested_time_available = False
                    reason = (
                        f"{matched_doc.full_name} is not available on {target_date.strftime('%A')}, "
                        f"{target_date.isoformat()}."
                    )
                    if schedule["next_working_date"]:
                        reason += f" Next working day: {schedule['next_working_date']}."
                else:
                    day_code = target_date.strftime("%a").lower()[:3]
                    day_scheds = [s for s in matched_doc.schedules.all() if s.is_active and s.day_of_week == day_code]
                    in_window = any(
                        (_time_to_minutes(s.start_time) or 0) <= req_min
                        and req_min + slot_mins <= (_time_to_minutes(s.end_time) or 0)
                        for s in day_scheds
                    )
                    if not in_window:
                        requested_time_available = False
                        sug_12, _ = get_hospital_nearest_available_slots(schedule, req_parsed, limit=4)
                        suggested_slots = sug_12
                        reason = (
                            f"{_format_time_12h(req_parsed)} is outside {matched_doc.full_name}'s OPD hours "
                            f"({schedule['working_hours']})."
                        )
                    else:
                        matched_slot = next(
                            (
                                s for s in schedule["slots"]
                                if abs((_time_to_minutes(_parse_time(s["time_24h"])) or 0) - req_min) < slot_mins
                            ),
                            None,
                        )
                        if matched_slot and not matched_slot["available"]:
                            requested_time_available = False
                            sug_12, _ = get_hospital_nearest_available_slots(schedule, req_parsed, limit=4)
                            suggested_slots = sug_12
                            reason = (
                                f"{_format_time_12h(req_parsed)} is already booked for {matched_doc.full_name} "
                                f"on {target_date.isoformat()}."
                            )
                        else:
                            requested_time_available = True
                            reason = f"{_format_time_12h(req_parsed)} is open."
            else:
                if _format_time_12h(req_parsed) in schedule["booked_slots"]:
                    requested_time_available = False
                    reason = (
                        f"{_format_time_12h(req_parsed)} is already booked for {matched_doc.full_name} "
                        f"on {target_date.isoformat()}."
                    )
                else:
                    requested_time_available = True
                    reason = f"{_format_time_12h(req_parsed)} is open."

        return {
            "success": True,
            "doctor_id": matched_doc.id,
            "doctor_name": matched_doc.full_name,
            "department_name": matched_doc.department.name if matched_doc.department else "",
            "room_number": matched_doc.room_number or "",
            "consultation_fee": fee_val,
            "date": schedule["date"],
            "is_working_day": schedule["is_working_day"],
            "has_configured_schedules": schedule["has_configured_schedules"],
            "working_hours": schedule["working_hours"],
            "next_working_date": schedule["next_working_date"],
            "requested_time_available": requested_time_available,
            "reason": reason,
            "available_slots": schedule["available_slots"],
            "suggested_slots": suggested_slots,
            "booked_slots": schedule["booked_slots"],
        }
    except Exception as e:
        logger.error(f"[Hospital Agent] check_hospital_slot_availability error: {e}", exc_info=True)
        return {"success": False, "error": "Could not check hospital slot availability right now."}


def book_hospital_appointment(
    company: Company,
    doctor_name: str,
    patient_name: str,
    patient_phone: str,
    appointment_date: Optional[str] = None,
    appointment_time: Optional[str] = None,
    visit_type: str = "new",
    chief_complaint: str = "",
    booking_source: str = "whatsapp_ai",
) -> Dict[str, Any]:
    """
    Matches an active HospitalDoctor by name/specialization/department (strictly scoped to `company`),
    enforces an explicit non-placeholder patient full name, atomically validates schedules/slots and
    creates a HospitalAppointment with the next daily token_number, returning a plain-text confirmation.
    """
    try:
        from datetime import datetime as _dt, timedelta as _td
        from operations.models import HospitalDoctor, HospitalAppointment
        from operations.hospital_views import HospitalSlotError, create_hospital_appointment_atomic, _parse_time

        if not company:
            return {"success": False, "error": "Hospital tenant context is missing."}

        clean_patient = str(patient_name or "").strip()
        if not clean_patient or clean_patient.lower() in _PLACEHOLDER_PATIENT_NAMES or len(clean_patient) < 2:
            return {
                "success": False,
                "needs_patient_name": True,
                "error": "Please ask the user for the patient's full name before confirming the appointment.",
            }

        clean_phone = str(patient_phone or "").strip()
        if not clean_phone:
            return {
                "success": False,
                "needs_patient_phone": True,
                "error": "Please confirm the contact phone number before confirming the appointment.",
            }

        today = timezone.localdate()
        raw_date = str(appointment_date or "").strip().lower()
        if not raw_date or raw_date == "today":
            target_date = today
        elif raw_date == "tomorrow":
            target_date = today + _td(days=1)
        else:
            try:
                target_date = _dt.strptime(raw_date[:10], "%Y-%m-%d").date()
            except ValueError:
                target_date = today

        parsed_time = _parse_time(appointment_time) if appointment_time else None

        matched_doc, doctors = _match_hospital_doctor(company, doctor_name)
        if not doctors:
            return {"success": False, "error": "No active doctors are currently listed in this hospital."}
        if not matched_doc:
            available_names = ", ".join(d.full_name for d in doctors[:6])
            return {
                "success": False,
                "error": f"Could not find a doctor matching {doctor_name}. Available doctors: {available_names}.",
            }

        src = booking_source if booking_source in (
            HospitalAppointment.SOURCE_WHATSAPP_AI,
            HospitalAppointment.SOURCE_WEB_VOICE_AI,
            HospitalAppointment.SOURCE_PHONE,
            HospitalAppointment.SOURCE_WALK_IN,
        ) else HospitalAppointment.SOURCE_WHATSAPP_AI

        try:
            appt = create_hospital_appointment_atomic(
                company=company,
                doctor=matched_doc,
                patient_name=clean_patient,
                patient_phone=clean_phone,
                appointment_date=target_date,
                appointment_time=parsed_time,
                visit_type=str(visit_type or "new").strip().lower(),
                booking_source=src,
                chief_complaint=str(chief_complaint or "").strip(),
            )
        except HospitalSlotError as se:
            return {
                "success": False,
                "error": se.message,
                "code": se.code,
                "working_hours": se.working_hours,
                "next_working_date": se.next_working_date,
                "suggested_slots": se.suggested_slots,
                "suggested_slots_24h": se.suggested_slots_24h,
            }

        fee_val = int(appt.consultation_fee) if appt.consultation_fee == int(appt.consultation_fee) else float(appt.consultation_fee)
        room_part = f" in {matched_doc.room_number}" if matched_doc.room_number else ""
        time_slot_str = ""
        if appt.appointment_time:
            time_slot_str = f" at {_format_time_12h(appt.appointment_time)}"
        else:
            # Include matching weekday OPD window if doctor has a schedule for target_date
            weekday_code = target_date.strftime("%a").lower()[:3]
            day_sched = next((s for s in matched_doc.schedules.all() if s.is_active and s.day_of_week == weekday_code), None)
            if day_sched:
                time_slot_str = f" ({_format_time_12h(day_sched.start_time)} to {_format_time_12h(day_sched.end_time)})"

        confirmation = (
            f"Appointment confirmed for {appt.patient_name} with {matched_doc.full_name} on "
            f"{appt.appointment_date.isoformat()}{time_slot_str}. Your Token Number is {appt.token_number}, "
            f"consultation fee is Rs. {fee_val}{room_part}."
        )
        return {
            "success": True,
            "appointment_id": appt.id,
            "patient_id": appt.patient_id,
            "patient_mrn": appt.patient.mrn if appt.patient else "",
            "token_number": appt.token_number,
            "doctor_name": matched_doc.full_name,
            "department_name": appt.department.name if appt.department else "",
            "appointment_date": appt.appointment_date.isoformat(),
            "appointment_time": _format_time_12h(appt.appointment_time) if appt.appointment_time else "",
            "consultation_fee": fee_val,
            "room_number": matched_doc.room_number or "",
            "booking_source": appt.booking_source,
            "confirmation_message": confirmation,
        }
    except Exception as e:
        logger.error(f"[Hospital Agent] book_hospital_appointment error: {e}", exc_info=True)
        return {"success": False, "error": "Could not complete hospital appointment booking right now."}


def check_medicine_availability(company: Company, query: str) -> Dict[str, Any]:
    """
    Searches PharmacyMedicine by brand_name, generic_name (salt), or SKU strictly scoped to `company`.
    Computes live non-expired batch stock and suggests in-stock same-salt alternatives if out of stock.
    """
    try:
        from django.db.models import Q
        from operations.models import PharmacyMedicine

        if not company:
            return {"success": False, "error": "Pharmacy tenant context is missing."}

        q = str(query or "").strip()
        if not q:
            return {"success": False, "error": "Please specify a medicine name or salt/generic name."}

        today = timezone.localdate()
        meds = list(
            PharmacyMedicine.objects.filter(company=company, is_active=True)
            .filter(Q(brand_name__icontains=q) | Q(generic_name__icontains=q) | Q(sku__icontains=q))
            .prefetch_related("batches")
            .order_by("brand_name")[:10]
        )

        def _non_expired_stock(med_obj) -> int:
            return sum(
                int(b.quantity_available or 0)
                for b in med_obj.batches.all()
                if b.expiry_date and b.expiry_date >= today and int(b.quantity_available or 0) > 0
            )

        if not meds:
            return {
                "success": True,
                "found": False,
                "query": q,
                "matches": [],
                "message": f"No medicine matching '{q}' was found in {company.name}'s inventory.",
            }

        matches = []
        for med in meds:
            avail = _non_expired_stock(med)
            entry = {
                "medicine_id": med.id,
                "brand_name": med.brand_name,
                "generic_name": med.generic_name,
                "dosage_strength": med.dosage_strength or "",
                "category": med.category,
                "unit_price": float(med.unit_price or 0),
                "requires_prescription": bool(med.requires_prescription),
                "in_stock": avail > 0,
                "available_stock": avail,
            }
            if avail <= 0 and (med.generic_name or "").strip():
                salt = med.generic_name.strip()
                alt_qs = (
                    PharmacyMedicine.objects.filter(company=company, is_active=True, generic_name__iexact=salt)
                    .exclude(pk=med.pk)
                    .prefetch_related("batches")[:5]
                )
                alts = []
                for alt in alt_qs:
                    alt_stock = _non_expired_stock(alt)
                    if alt_stock > 0:
                        alts.append({
                            "medicine_id": alt.id,
                            "brand_name": alt.brand_name,
                            "generic_name": alt.generic_name,
                            "dosage_strength": alt.dosage_strength or "",
                            "unit_price": float(alt.unit_price or 0),
                            "requires_prescription": bool(alt.requires_prescription),
                            "available_stock": alt_stock,
                        })
                entry["same_salt_alternatives"] = alts
            matches.append(entry)

        return {
            "success": True,
            "found": True,
            "query": q,
            "matches": matches,
        }
    except Exception as e:
        logger.error(f"[Pharmacy Agent] check_medicine_availability error: {e}", exc_info=True)
        return {"success": False, "error": "Could not check medicine availability right now."}


def create_pharmacy_order(
    company: Company,
    customer_name: str,
    customer_phone: str,
    items: List[Dict[str, Any]],
    order_type: str = "delivery",
    delivery_address: str = "",
    source: str = "whatsapp",
    notes: str = "",
) -> Dict[str, Any]:
    """
    Validates explicit customer identity (rejects placeholder names), resolves medicines in `company`,
    and delegates to `create_pharmacy_order_atomic` (FIFO deduction for OTC, awaiting_rx hold for Rx).
    """
    try:
        from django.db.models import Q
        from operations.models import PharmacyMedicine, PharmacyOrder
        from operations.pharmacy_views import create_pharmacy_order_atomic

        if not company:
            return {"success": False, "error": "Pharmacy tenant context is missing."}

        clean_name = str(customer_name or "").strip()
        if not clean_name or clean_name.lower() in _PLACEHOLDER_PATIENT_NAMES or len(clean_name) < 2:
            return {
                "success": False,
                "needs_customer_name": True,
                "error": "Please ask the customer for their full name before placing the pharmacy order.",
            }

        clean_phone = str(customer_phone or "").strip()
        if not clean_phone:
            return {
                "success": False,
                "needs_customer_phone": True,
                "error": "Please confirm the customer's contact phone number before placing the order.",
            }

        otype = str(order_type or "delivery").strip().lower()
        if otype not in (PharmacyOrder.TYPE_DELIVERY, PharmacyOrder.TYPE_PICKUP, PharmacyOrder.TYPE_WALK_IN):
            otype = PharmacyOrder.TYPE_DELIVERY

        clean_addr = str(delivery_address or "").strip()
        if otype == PharmacyOrder.TYPE_DELIVERY and not clean_addr:
            return {
                "success": False,
                "needs_delivery_address": True,
                "error": "Please ask the customer for their delivery address (or confirm if they prefer pickup).",
            }

        if not items or not isinstance(items, list):
            return {"success": False, "error": "Please specify at least one medicine to order."}

        resolved_payload = []
        for row in items:
            if not isinstance(row, dict):
                continue
            qty = max(1, int(row.get("quantity") or 1))
            med = None
            med_id = row.get("medicine_id")
            if med_id:
                med = PharmacyMedicine.objects.filter(company=company, pk=med_id, is_active=True).first()
            if not med:
                mname = str(row.get("medicine_name") or row.get("name") or "").strip()
                if mname:
                    med = (
                        PharmacyMedicine.objects.filter(company=company, is_active=True)
                        .filter(Q(brand_name__iexact=mname) | Q(brand_name__icontains=mname) | Q(generic_name__icontains=mname))
                        .first()
                    )
            if not med:
                return {
                    "success": False,
                    "error": f"Medicine '{row.get('medicine_name') or med_id}' was not found in {company.name}'s inventory.",
                }
            resolved_payload.append({"medicine_id": med.id, "quantity": qty})

        src = PharmacyOrder.SRC_WEB_AGENT if source == "web_agent" else PharmacyOrder.SRC_WHATSAPP
        pay_method = PharmacyOrder.METHOD_COD if otype == PharmacyOrder.TYPE_DELIVERY else PharmacyOrder.METHOD_CASH

        order = create_pharmacy_order_atomic(
            company=company,
            items_payload=resolved_payload,
            customer_name=clean_name,
            customer_phone=clean_phone,
            delivery_address=clean_addr,
            order_type=otype,
            source=src,
            payment_status=PharmacyOrder.PAYMENT_UNPAID,
            payment_method=pay_method,
            notes=str(notes or "").strip(),
        )

        if order.status == PharmacyOrder.STATUS_AWAITING_RX:
            msg = (
                f"Order {order.order_number} has been created (Total: Rs. {int(order.total_amount)}) "
                f"and is currently Awaiting Prescription Verification because it includes a prescription-only (Rx) medicine. "
                f"Please send a clear photo of your doctor's prescription right here on WhatsApp so our pharmacist can approve and dispatch it."
            )
        else:
            msg = (
                f"Order {order.order_number} is confirmed for {order.customer_name} "
                f"(Total: Rs. {int(order.total_amount)}, {order.get_order_type_display()})."
            )

        return {
            "success": True,
            "order_id": order.id,
            "order_number": order.order_number,
            "status": order.status,
            "requires_rx": bool(order.requires_rx),
            "stock_deducted": bool(order.stock_deducted),
            "total_amount": float(order.total_amount or 0),
            "confirmation_message": msg,
        }
    except ValueError as ve:
        return {"success": False, "error": str(ve)}
    except Exception as e:
        logger.error(f"[Pharmacy Agent] create_pharmacy_order error: {e}", exc_info=True)
        return {"success": False, "error": "Could not place the pharmacy order right now."}


def check_pharmacy_order_status(
    company: Company,
    order_number: str = "",
    customer_phone: str = "",
) -> Dict[str, Any]:
    """Looks up a PharmacyOrder strictly scoped to `company` by order_number or normalized phone."""
    try:
        from operations.models import PharmacyOrder
        from operations.pharmacy_views import _normalize_phone_digits

        if not company:
            return {"success": False, "error": "Pharmacy tenant context is missing."}

        qs = PharmacyOrder.objects.filter(company=company).prefetch_related("items").order_by("-created_at")
        order = None
        clean_num = str(order_number or "").strip()
        if clean_num:
            order = qs.filter(order_number__iexact=clean_num).first()

        if not order and customer_phone:
            norm = _normalize_phone_digits(customer_phone)
            if norm:
                for cand in qs[:50]:
                    if _normalize_phone_digits(cand.customer_phone) == norm:
                        order = cand
                        break

        if not order:
            return {
                "success": True,
                "found": False,
                "message": "No matching pharmacy order was found.",
            }

        items_summary = [
            {"medicine_name": it.medicine_name, "quantity": int(it.quantity), "line_total": float(it.line_total or 0)}
            for it in order.items.all()
        ]
        return {
            "success": True,
            "found": True,
            "order_number": order.order_number,
            "status": order.status,
            "status_label": order.get_status_display(),
            "requires_rx": bool(order.requires_rx),
            "total_amount": float(order.total_amount or 0),
            "payment_status": order.payment_status,
            "order_type": order.order_type,
            "items": items_summary,
        }
    except Exception as e:
        logger.error(f"[Pharmacy Agent] check_pharmacy_order_status error: {e}", exc_info=True)
        return {"success": False, "error": "Could not check pharmacy order status right now."}


_SEARCH_STOP_WORDS = {
    "ek", "aik", "ik", "do", "teen", "char", "paanch",
    "kilo", "kg", "kgs", "gram", "grams", "gm", "darjan", "dozen",
    "liter", "litre", "ltr", "pack", "packet", "bottle", "bag", "piece", "pcs",
    "chahiye", "chahie", "mangwana", "mangwani", "dena", "dein", "bhej", "bhejo",
    "available", "hai", "hain", "kya", "kia", "please", "pls", "sir",
    "mujhe", "mujhay", "humain", "for", "the", "fresh", "of", "a", "an",
    "want", "need", "order", "buy", "get", "me", "i", "to", "is", "are", "you",
    "have", "price", "rate", "kitne", "kitna", "kitni", "ka", "ki", "ke", "se",
    "ko", "aur", "and", "or", "with", "in", "on", "my", "some", "item", "items",
    "product", "products",
}

_GROCERY_ROMAN_URDU_SYNONYMS = {
    "tamatar": ["tomato"],
    "tamaatar": ["tomato"],
    "tamater": ["tomato"],
    "anda": ["egg"],
    "anday": ["egg"],
    "ande": ["egg"],
    "andaa": ["egg"],
    "pyaz": ["onion"],
    "piyaz": ["onion"],
    "pyaaz": ["onion"],
    "piaz": ["onion"],
    "doodh": ["milk"],
    "dudh": ["milk"],
    "dood": ["milk"],
    "chawal": ["rice"],
    "chaawal": ["rice"],
    "basmati": ["rice", "basmati"],
    "atta": ["atta", "flour"],
    "aata": ["atta", "flour"],
    "ata": ["atta", "flour"],
    "chakki": ["atta", "flour"],
    "murgi": ["chicken"],
    "murghi": ["chicken"],
    "chiken": ["chicken"],
    "gosht": ["chicken", "meat", "beef", "mutton"],
    "chai": ["tea"],
    "chaai": ["tea"],
    "patti": ["tea"],
    "double roti": ["bread"],
    "roti": ["bread"],
    "bread": ["bread"],
    "surf": ["washing", "detergent", "powder"],
    "sabun": ["soap", "washing"],
    "saabun": ["soap", "washing"],
    "aloo": ["potato"],
    "alu": ["potato"],
    "aaloo": ["potato"],
    "cheeni": ["sugar"],
    "chini": ["sugar"],
    "tel": ["oil"],
    "tail": ["oil"],
    "ghee": ["oil", "ghee"],
    "makhan": ["butter"],
    "makkhan": ["butter"],
    "dahi": ["yogurt", "curd"],
    "namak": ["salt"],
    "daal": ["dal", "lentil"],
    "dal": ["dal", "lentil"],
    "seb": ["apple"],
    "kela": ["banana"],
    "kelay": ["banana"],
    "nimbu": ["lemon"],
    "leemu": ["lemon"],
    "mirch": ["chili", "pepper"],
    "lahsan": ["garlic"],
    "adrak": ["ginger"],
    "kheera": ["cucumber"],
    "gajar": ["carrot"],
    "palak": ["spinach"],
}


def _stem_search_token(tok: str) -> str:
    """Basic singular/plural normalization for product lookup tokens."""
    if len(tok) < 4:
        return tok
    if tok.endswith("ies") and len(tok) >= 5:
        return tok[:-3] + "y"
    if tok.endswith("oes") and len(tok) >= 5:
        return tok[:-2]
    if any(tok.endswith(sfx) for sfx in ("ses", "xes", "ches", "shes")) and len(tok) >= 5:
        return tok[:-2]
    if tok.endswith("s") and not tok.endswith(("ss", "us")):
        return tok[:-1]
    return tok


def _extract_search_tokens(query: str, expand_grocery: bool = False) -> List[str]:
    """
    Splits compound English/Roman Urdu queries into meaningful search tokens,
    removing unit/quantity filler words, trimming simple plurals, and expanding
    Roman Urdu grocery terms into English equivalents.
    """
    q = str(query or "").strip().lower()
    if not q:
        return []

    seen = set()
    ordered: List[str] = []

    def _add(tok: str):
        t = tok.strip().lower()
        if t and t not in seen:
            seen.add(t)
            ordered.append(t)

    if expand_grocery:
        for phrase, mapped in _GROCERY_ROMAN_URDU_SYNONYMS.items():
            if " " in phrase and phrase in q:
                for m in mapped:
                    _add(m)

    parts = re.split(r"[,&+/|;]+|\band\b|\baur\b|\bor\b|\s+", q)
    for raw in parts:
        tok = re.sub(r"[^a-z0-9\-]", "", raw.strip())
        if not tok or tok.isdigit() or len(tok) < 2 or tok in _SEARCH_STOP_WORDS:
            continue
        stemmed = _stem_search_token(tok)
        _add(tok)
        if stemmed != tok and len(stemmed) >= 2:
            _add(stemmed)
        if expand_grocery:
            for key in (tok, stemmed):
                for m in _GROCERY_ROMAN_URDU_SYNONYMS.get(key, ()):
                    _add(m)
    return ordered


def search_retail_catalog(
    company: Company,
    query: str = "",
    category: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Searches active RetailProduct and RetailVariant rows strictly scoped to `company`.
    Supports multi-item compound queries and singular/plural normalization, with browse fallback.
    """
    try:
        from operations.models import RetailProduct
        from operations.retail_views import _variant_label

        if not company:
            return {"success": False, "error": "Retail store tenant context is missing."}

        qs = (
            RetailProduct.objects.filter(company=company, is_active=True)
            .prefetch_related("variants")
            .order_by("name", "id")
        )
        cat = str(category or "").strip().lower()
        if cat and cat != "all":
            qs = qs.filter(category=cat)

        eligible = list(qs)
        q = str(query or "").strip().lower()
        tokens = _extract_search_tokens(q, expand_grocery=False) if q else []

        def _serialize_retail_product(p_obj, active_vars):
            eff_stock = sum(int(v.stock_qty or 0) for v in active_vars) if (p_obj.has_variants or active_vars) else int(p_obj.stock_qty or 0)
            return {
                "product_id": p_obj.id,
                "sku": p_obj.sku,
                "name": p_obj.name,
                "brand": p_obj.brand or "",
                "category": p_obj.get_category_display(),
                "selling_price": float(p_obj.selling_price or 0),
                "tax_percent": float(p_obj.tax_percent or 0),
                "stock_qty": eff_stock,
                "in_stock": eff_stock > 0,
                "variants": [
                    {
                        "variant_id": v.id,
                        "variant_sku": v.variant_sku,
                        "label": _variant_label(v),
                        "size": v.size or "",
                        "color": v.color or "",
                        "spec_label": v.spec_label or "",
                        "price": float(v.price_override if v.price_override is not None else p_obj.selling_price or 0),
                        "stock_qty": int(v.stock_qty or 0),
                        "in_stock": int(v.stock_qty or 0) > 0,
                    }
                    for v in active_vars
                ],
            }

        scored = []
        for p in eligible:
            active_vars = [v for v in p.variants.all() if v.is_active]
            hay = f"{p.name} {p.brand} {p.sku} {p.category} {p.get_category_display()} {p.description}".lower()
            var_hay = " ".join(f"{v.variant_sku} {v.size} {v.color} {v.spec_label}" for v in active_vars).lower()
            combined_hay = f"{hay} {var_hay}"
            if q:
                score = 0
                if q in combined_hay:
                    score += 10
                if tokens:
                    matched_tokens = {t for t in tokens if t in combined_hay}
                    for t in matched_tokens:
                        score += 3 if t in p.name.lower() else 2
                if score <= 0:
                    continue
                scored.append((score, _serialize_retail_product(p, active_vars)))
            else:
                scored.append((1, _serialize_retail_product(p, active_vars)))

        fallback_browse = False
        if q and not scored:
            fallback_browse = True
            for p in eligible:
                active_vars = [v for v in p.variants.all() if v.is_active]
                ser = _serialize_retail_product(p, active_vars)
                if ser["in_stock"]:
                    scored.append((0, ser))
            if not scored:
                scored = [(0, _serialize_retail_product(p, [v for v in p.variants.all() if v.is_active])) for p in eligible]

        if q and not fallback_browse:
            scored.sort(key=lambda pair: (-pair[0], not pair[1]["in_stock"], pair[1]["name"].lower()))

        matches = [pair[1] for pair in scored]
        return {
            "success": True,
            "count": len(matches),
            "fallback_browse": fallback_browse,
            "products": matches[:20],
        }
    except Exception as e:
        logger.error(f"[Retail Agent] search_retail_catalog error: {e}", exc_info=True)
        return {"success": False, "error": "Could not search retail catalog right now."}


def create_retail_order(
    company: Company,
    customer_name: str,
    customer_phone: str,
    items: list,
    order_type: str = "delivery",
    delivery_address: str = "",
    payment_method: str = "cod",
    source: str = "whatsapp",
    notes: str = "",
) -> Dict[str, Any]:
    """
    Validates shopper identity (non-placeholder full name, confirmed phone, delivery address when
    order_type=='delivery'), resolves requested products/variants scoped to `company`, and places an
    atomic RetailOrder via `create_retail_order_atomic`.
    """
    try:
        from operations.models import RetailOrder, RetailProduct
        from operations.retail_views import RetailStockError, create_retail_order_atomic

        if not company:
            return {"success": False, "error": "Retail store tenant context is missing."}

        clean_name = str(customer_name or "").strip()
        if not clean_name or clean_name.lower() in _PLACEHOLDER_PATIENT_NAMES or len(clean_name) < 2:
            return {
                "success": False,
                "needs_customer_name": True,
                "error": "Please ask the customer for their full name before placing the retail order.",
            }

        clean_phone = str(customer_phone or "").strip()
        if not clean_phone:
            return {
                "success": False,
                "needs_customer_phone": True,
                "error": "Please confirm the customer's phone number before placing the order.",
            }

        otype = str(order_type or "delivery").strip().lower()
        if otype not in (RetailOrder.TYPE_DELIVERY, RetailOrder.TYPE_PICKUP, RetailOrder.TYPE_POS_WALKIN):
            otype = RetailOrder.TYPE_DELIVERY

        clean_addr = str(delivery_address or "").strip()
        if otype == RetailOrder.TYPE_DELIVERY and not clean_addr:
            return {
                "success": False,
                "needs_delivery_address": True,
                "error": "Please ask the customer for their delivery address (or confirm store pickup).",
            }

        if not items or not isinstance(items, list):
            return {"success": False, "error": "Please specify at least one product and quantity."}

        all_prods = list(
            RetailProduct.objects.filter(company=company, is_active=True).prefetch_related("variants")
        )
        resolved_lines = []
        for raw in items:
            if not isinstance(raw, dict):
                continue
            qty = int(raw.get("quantity") or 1)
            pid = raw.get("product_id")
            vid = raw.get("variant_id")
            sku_q = str(raw.get("sku") or "").strip().lower()
            name_q = str(raw.get("product_name") or raw.get("name") or "").strip().lower()
            size_q = str(raw.get("size") or "").strip().lower()
            color_q = str(raw.get("color") or "").strip().lower()
            spec_q = str(raw.get("spec_label") or "").strip().lower()

            matched_prod = None
            matched_var = None

            if pid:
                matched_prod = next((p for p in all_prods if p.id == int(pid)), None)
            if not matched_prod and sku_q:
                for p in all_prods:
                    if p.sku.lower() == sku_q:
                        matched_prod = p
                        break
                    for v in p.variants.all():
                        if v.is_active and v.variant_sku.lower() == sku_q:
                            matched_prod = p
                            matched_var = v
                            break
                    if matched_prod:
                        break
            if not matched_prod and name_q:
                matched_prod = next((p for p in all_prods if name_q in p.name.lower()), None)
                if not matched_prod:
                    tokens = _extract_search_tokens(name_q, expand_grocery=False)
                    if tokens:
                        best_score = 0
                        for p in all_prods:
                            hay = f"{p.name} {p.brand} {p.sku}".lower()
                            hits = sum(1 for t in tokens if t in hay)
                            if hits > best_score:
                                best_score = hits
                                matched_prod = p
            if not matched_prod and vid:
                for p in all_prods:
                    v = next((vx for vx in p.variants.all() if vx.is_active and vx.id == int(vid)), None)
                    if v:
                        matched_prod = p
                        matched_var = v
                        break

            if not matched_prod:
                label = raw.get("product_name") or raw.get("sku") or "requested product"
                return {
                    "success": False,
                    "error": f"Could not find '{label}' in this store's active catalog. Call `search_retail_catalog` first.",
                }

            active_vars = [v for v in matched_prod.variants.all() if v.is_active]
            if vid and not matched_var:
                matched_var = next((v for v in active_vars if v.id == int(vid)), None)
            if not matched_var and active_vars and (size_q or color_q or spec_q):
                for v in active_vars:
                    if (
                        (not size_q or size_q == (v.size or "").lower())
                        and (not color_q or color_q == (v.color or "").lower())
                        and (not spec_q or spec_q in (v.spec_label or "").lower())
                    ):
                        matched_var = v
                        break
                if not matched_var:
                    opts = ", ".join(
                        f"{v.size} {v.color} {v.spec_label}".strip() + f" ({v.stock_qty} left)"
                        for v in active_vars
                    )
                    return {
                        "success": False,
                        "error": f"Requested variant not found for {matched_prod.name}. Available variants: {opts}.",
                    }

            resolved_lines.append({
                "product_id": matched_prod.id,
                "variant_id": matched_var.id if matched_var else None,
                "quantity": qty,
            })

        src = source if source in (
            RetailOrder.SOURCE_WHATSAPP,
            RetailOrder.SOURCE_WEB_AGENT,
            RetailOrder.SOURCE_POS,
            RetailOrder.SOURCE_DASHBOARD,
        ) else RetailOrder.SOURCE_WHATSAPP

        try:
            order = create_retail_order_atomic(
                company=company,
                items=resolved_lines,
                customer_name=clean_name,
                customer_phone=clean_phone,
                order_type=otype,
                source=src,
                delivery_address=clean_addr,
                payment_method=payment_method or RetailOrder.PAY_COD,
                notes=str(notes or "").strip(),
            )
        except RetailStockError as se:
            return {
                "success": False,
                "error": se.message,
                "code": se.code,
                "available_qty": se.available_qty,
                "requested_qty": se.requested_qty,
            }

        items_summary = ", ".join(
            f"{oi.quantity}x {oi.item_title}" + (f" ({oi.variant_label})" if oi.variant_label else "")
            for oi in order.items.all()
        )
        total_val = int(order.total_amount) if order.total_amount == int(order.total_amount) else float(order.total_amount)
        return {
            "success": True,
            "order_id": order.id,
            "order_number": order.order_number,
            "customer_code": order.customer.customer_code if order.customer else "",
            "status": order.status,
            "status_label": order.get_status_display(),
            "total_amount": total_val,
            "payment_method": order.payment_method,
            "items_summary": items_summary,
            "confirmation_message": (
                f"Order {order.order_number} confirmed for {order.customer_name}: {items_summary}. "
                f"Total Rs. {total_val} ({order.get_payment_method_display()}), status: {order.get_status_display()}."
            ),
        }
    except Exception as e:
        logger.error(f"[Retail Agent] create_retail_order error: {e}", exc_info=True)
        return {"success": False, "error": "Could not create retail order right now."}


def check_retail_order_status(
    company: Company,
    order_number: str = "",
    customer_phone: str = "",
) -> Dict[str, Any]:
    """Looks up a RetailOrder strictly scoped to `company` by order_number or normalized customer phone."""
    try:
        from operations.models import RetailOrder
        from operations.retail_views import _retail_normalize_phone

        if not company:
            return {"success": False, "error": "Retail store tenant context is missing."}

        qs = RetailOrder.objects.filter(company=company).prefetch_related("items").order_by("-created_at", "-id")
        order = None
        clean_num = str(order_number or "").strip()
        if clean_num:
            order = qs.filter(order_number__iexact=clean_num).first()

        if not order and customer_phone:
            norm = _retail_normalize_phone(customer_phone)
            if norm:
                for cand in qs[:50]:
                    if _retail_normalize_phone(cand.customer_phone) == norm:
                        order = cand
                        break

        if not order:
            return {
                "success": True,
                "found": False,
                "message": "No matching retail order was found.",
            }

        items_summary = ", ".join(
            f"{oi.quantity}x {oi.item_title}" + (f" ({oi.variant_label})" if oi.variant_label else "")
            for oi in order.items.all()
        )
        return {
            "success": True,
            "found": True,
            "order_number": order.order_number,
            "status": order.status,
            "status_label": order.get_status_display(),
            "payment_status": order.payment_status,
            "total_amount": float(order.total_amount or 0),
            "items_summary": items_summary,
            "tracking_summary": (
                f"Order {order.order_number} is currently {order.get_status_display()} "
                f"(Total Rs. {float(order.total_amount or 0):.0f}, Payment: {order.get_payment_status_display()})."
            ),
        }
    except Exception as e:
        logger.error(f"[Retail Agent] check_retail_order_status error: {e}", exc_info=True)
        return {"success": False, "error": "Could not check retail order status right now."}


def search_grocery_catalog(
    company: Company,
    query: str = "",
    category: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Searches active, non-expired GroceryProduct rows strictly scoped to `company`.
    Supports Roman Urdu grocery synonyms (tamatar, anday, doodh, etc.), multi-item
    compound queries ("ek kilo tamatar aur ek darjan anday"), plural trimming, and
    returns active in-stock items as a browse fallback instead of an empty list.
    """
    try:
        from operations.models import GroceryProduct

        if not company:
            return {"success": False, "error": "Grocery mart tenant context is missing."}

        today = timezone.localdate()
        qs = GroceryProduct.objects.filter(company=company, is_active=True).order_by("name", "id")
        cat = str(category or "").strip().lower()
        if cat and cat != "all":
            qs = qs.filter(category=cat)

        eligible = [
            p for p in qs
            if not (p.is_perishable and p.expiry_date and p.expiry_date < today)
        ]

        def _serialize_grocery_product(p_obj):
            qty_f = float(p_obj.stock_qty or 0)
            return {
                "product_id": p_obj.id,
                "sku": p_obj.sku,
                "name": p_obj.name,
                "brand": p_obj.brand or "",
                "category": p_obj.get_category_display(),
                "unit": p_obj.unit,
                "selling_price": float(p_obj.selling_price or 0),
                "stock_qty": qty_f,
                "in_stock": qty_f > 0,
                "is_perishable": bool(p_obj.is_perishable),
                "expiry_date": p_obj.expiry_date.isoformat() if p_obj.expiry_date else None,
            }

        q = str(query or "").strip().lower()
        tokens = _extract_search_tokens(q, expand_grocery=True) if q else []

        scored = []
        for p in eligible:
            hay = f"{p.name} {p.brand} {p.sku} {p.category} {p.get_category_display()} {p.aisle_location}".lower()
            if q:
                score = 0
                if q in hay:
                    score += 10
                if tokens:
                    matched_tokens = {t for t in tokens if t in hay}
                    for t in matched_tokens:
                        score += 3 if t in p.name.lower() else 2
                if score <= 0:
                    continue
                scored.append((score, _serialize_grocery_product(p)))
            else:
                scored.append((1, _serialize_grocery_product(p)))

        fallback_browse = False
        if q and not scored:
            fallback_browse = True
            for p in eligible:
                if float(p.stock_qty or 0) > 0:
                    scored.append((0, _serialize_grocery_product(p)))
            if not scored:
                scored = [(0, _serialize_grocery_product(p)) for p in eligible]

        if q and not fallback_browse:
            scored.sort(key=lambda pair: (-pair[0], not pair[1]["in_stock"], pair[1]["name"].lower()))

        matches = [pair[1] for pair in scored]
        return {
            "success": True,
            "count": len(matches),
            "fallback_browse": fallback_browse,
            "products": matches[:25],
        }
    except Exception as e:
        logger.error(f"[Grocery Agent] search_grocery_catalog error: {e}", exc_info=True)
        return {"success": False, "error": "Could not search grocery catalog right now."}


def create_grocery_order(
    company: Company,
    customer_name: str,
    customer_phone: str,
    items: list,
    order_type: str = "delivery",
    delivery_slot: str = "express",
    delivery_address: str = "",
    payment_method: str = "cod",
    source: str = "whatsapp",
    notes: str = "",
) -> Dict[str, Any]:
    """
    Validates shopper identity (full name, phone, delivery address for delivery orders),
    resolves multi-item fractional quantities strictly scoped to `company`, and creates an
    atomic GroceryOrder via `create_grocery_order_atomic`.
    """
    try:
        from operations.models import GroceryOrder, GroceryProduct
        from operations.grocery_ops_views import GroceryStockError, create_grocery_order_atomic

        if not company:
            return {"success": False, "error": "Grocery mart tenant context is missing."}

        clean_name = str(customer_name or "").strip()
        if not clean_name or clean_name.lower() in _PLACEHOLDER_PATIENT_NAMES or len(clean_name) < 2:
            return {
                "success": False,
                "needs_customer_name": True,
                "error": "Please ask the shopper for their full name before placing the grocery order.",
            }

        clean_phone = str(customer_phone or "").strip()
        if not clean_phone:
            return {
                "success": False,
                "needs_customer_phone": True,
                "error": "Please confirm the contact phone number before placing the order.",
            }

        otype = str(order_type or "delivery").strip().lower()
        if otype not in (GroceryOrder.TYPE_DELIVERY, GroceryOrder.TYPE_PICKUP, GroceryOrder.TYPE_POS_WALKIN):
            otype = GroceryOrder.TYPE_DELIVERY

        clean_addr = str(delivery_address or "").strip()
        if otype == GroceryOrder.TYPE_DELIVERY and not clean_addr:
            return {
                "success": False,
                "needs_delivery_address": True,
                "error": "Please ask the shopper for their delivery address (or confirm mart pickup).",
            }

        if not items or not isinstance(items, list):
            return {"success": False, "error": "Please specify at least one grocery item and quantity."}

        all_prods = list(GroceryProduct.objects.filter(company=company, is_active=True))
        resolved_lines = []
        for raw in items:
            if not isinstance(raw, dict):
                continue
            qty_val = raw.get("quantity")
            pid = raw.get("product_id")
            sku_q = str(raw.get("sku") or "").strip().lower()
            name_q = str(raw.get("product_name") or raw.get("item_name") or raw.get("name") or "").strip().lower()

            matched = None
            if pid:
                matched = next((p for p in all_prods if p.id == int(pid)), None)
            if not matched and sku_q:
                matched = next((p for p in all_prods if p.sku.lower() == sku_q), None)
            if not matched and name_q:
                matched = next((p for p in all_prods if name_q in p.name.lower()), None)
                if not matched:
                    tokens = _extract_search_tokens(name_q, expand_grocery=True)
                    if tokens:
                        best_score = 0
                        for p in all_prods:
                            hay = f"{p.name} {p.brand} {p.sku}".lower()
                            hits = sum(1 for t in tokens if t in hay)
                            if hits == len(tokens):
                                matched = p
                                break
                            if hits > best_score:
                                best_score = hits
                                matched = p

            if not matched:
                label = raw.get("product_name") or raw.get("item_name") or raw.get("sku") or "requested item"
                return {
                    "success": False,
                    "error": f"Could not find '{label}' in this mart's active inventory. Call `search_grocery_catalog` first.",
                }

            resolved_lines.append({
                "product_id": matched.id,
                "quantity": qty_val,
            })

        src = source if source in (
            GroceryOrder.SOURCE_WHATSAPP,
            GroceryOrder.SOURCE_WEB_AGENT,
            GroceryOrder.SOURCE_POS,
            GroceryOrder.SOURCE_DASHBOARD,
        ) else GroceryOrder.SOURCE_WHATSAPP

        try:
            order = create_grocery_order_atomic(
                company=company,
                items=resolved_lines,
                customer_name=clean_name,
                customer_phone=clean_phone,
                order_type=otype,
                source=src,
                delivery_slot=delivery_slot,
                delivery_address=clean_addr,
                payment_method=payment_method or GroceryOrder.PAY_COD,
                notes=str(notes or "").strip(),
            )
        except GroceryStockError as se:
            return {
                "success": False,
                "error": se.message,
                "code": se.code,
                "available_qty": se.available_qty,
                "unit": se.unit,
                "requested_qty": se.requested_qty,
            }

        items_summary = ", ".join(
            f"{float(oi.quantity):g} {oi.unit} {oi.item_name}"
            for oi in order.items.all()
        )
        total_val = int(order.total_amount) if order.total_amount == int(order.total_amount) else float(order.total_amount)
        return {
            "success": True,
            "order_id": order.id,
            "order_number": order.order_number,
            "customer_code": order.customer.customer_code if order.customer else "",
            "delivery_slot": order.delivery_slot,
            "delivery_slot_label": order.get_delivery_slot_display(),
            "status": order.status,
            "status_label": order.get_status_display(),
            "total_amount": total_val,
            "payment_method": order.payment_method,
            "items_summary": items_summary,
            "confirmation_message": (
                f"Order {order.order_number} confirmed for {order.customer_name} ({order.get_delivery_slot_display()}): "
                f"{items_summary}. Total Rs. {total_val} ({order.get_payment_method_display()}), status: {order.get_status_display()}."
            ),
        }
    except Exception as e:
        logger.error(f"[Grocery Agent] create_grocery_order error: {e}", exc_info=True)
        return {"success": False, "error": "Could not create grocery order right now."}


def check_grocery_order_status(
    company: Company,
    order_number: str = "",
    customer_phone: str = "",
) -> Dict[str, Any]:
    """Looks up a GroceryOrder strictly scoped to `company` by order_number or normalized phone."""
    try:
        from operations.models import GroceryOrder
        from operations.grocery_ops_views import _grocery_normalize_phone

        if not company:
            return {"success": False, "error": "Grocery mart tenant context is missing."}

        qs = GroceryOrder.objects.filter(company=company).prefetch_related("items").order_by("-created_at", "-id")
        order = None
        clean_num = str(order_number or "").strip()
        if clean_num:
            order = qs.filter(order_number__iexact=clean_num).first()

        if not order and customer_phone:
            norm = _grocery_normalize_phone(customer_phone)
            if norm:
                for cand in qs[:50]:
                    if _grocery_normalize_phone(cand.customer_phone) == norm:
                        order = cand
                        break

        if not order:
            return {
                "success": True,
                "found": False,
                "message": "No matching grocery order was found.",
            }

        items_summary = ", ".join(
            f"{float(oi.quantity):g} {oi.unit} {oi.item_name}"
            for oi in order.items.all()
        )
        return {
            "success": True,
            "found": True,
            "order_number": order.order_number,
            "status": order.status,
            "status_label": order.get_status_display(),
            "delivery_slot": order.delivery_slot,
            "delivery_slot_label": order.get_delivery_slot_display(),
            "payment_status": order.payment_status,
            "total_amount": float(order.total_amount or 0),
            "items_summary": items_summary,
            "tracking_summary": (
                f"Order {order.order_number} ({order.get_delivery_slot_display()}) is currently "
                f"{order.get_status_display()} — Total Rs. {float(order.total_amount or 0):.0f} ({order.get_payment_status_display()})."
            ),
        }
    except Exception as e:
        logger.error(f"[Grocery Agent] check_grocery_order_status error: {e}", exc_info=True)
        return {"success": False, "error": "Could not check grocery order status right now."}


def list_clinic_doctors_and_services(company: Company, query: str = "") -> Dict[str, Any]:
    """Lists active ClinicDoctor and ClinicService records scoped strictly to `company`."""
    try:
        from django.db.models import Q
        from operations.models import ClinicDoctor, ClinicService

        if not company:
            return {"success": False, "error": "Clinic tenant context is missing."}

        q = str(query or "").strip()
        doc_qs = ClinicDoctor.objects.filter(company=company, is_active=True)
        srv_qs = ClinicService.objects.filter(company=company, is_active=True)
        if q:
            doc_qs = doc_qs.filter(
                Q(full_name__icontains=q) | Q(specialization__icontains=q) | Q(qualification__icontains=q)
            )
            srv_qs = srv_qs.filter(Q(name__icontains=q) | Q(category__icontains=q))

        docs = [
            {
                "doctor_id": d.id,
                "full_name": d.full_name,
                "specialization": d.specialization or "",
                "qualification": d.qualification or "",
                "room_number": d.room_number or "",
                "available_days": d.available_days if isinstance(d.available_days, list) else [],
                "start_time": _format_time_12h(d.start_time) if d.start_time else "",
                "end_time": _format_time_12h(d.end_time) if d.end_time else "",
                "consultation_fee": float(d.consultation_fee or 0),
                "follow_up_fee": float(d.follow_up_fee or 0),
            }
            for d in doc_qs.order_by("full_name")[:20]
        ]
        srvs = [
            {
                "service_id": s.id,
                "name": s.name,
                "category": s.category,
                "price": float(s.price or 0),
                "duration_minutes": int(s.duration_minutes or 15),
            }
            for s in srv_qs.order_by("category", "name")[:25]
        ]
        return {
            "success": True,
            "doctors": docs,
            "services": srvs,
        }
    except Exception as e:
        logger.error(f"[Clinic Agent] list_clinic_doctors_and_services error: {e}", exc_info=True)
        return {"success": False, "error": "Could not load clinic doctors and services right now."}


def _resolve_clinic_doctor_and_date(company: Company, doctor_name_or_id: str, appointment_date: Optional[str]):
    from datetime import datetime as _dt, timedelta as _td
    from operations.models import ClinicDoctor

    doctors = list(ClinicDoctor.objects.filter(company=company, is_active=True).order_by("full_name"))
    if not doctors:
        return None, None, "No active doctors are currently listed in this clinic."

    raw_doc = str(doctor_name_or_id or "").strip()
    matched_doc = None
    if raw_doc.isdigit():
        matched_doc = next((d for d in doctors if d.id == int(raw_doc)), None)
    if not matched_doc and raw_doc:
        q = raw_doc.lower()
        for d in doctors:
            if q in (d.full_name or "").lower():
                matched_doc = d
                break
        if not matched_doc:
            for d in doctors:
                spec = (d.specialization or "").lower()
                if q in spec or spec in q:
                    matched_doc = d
                    break
    if not matched_doc:
        available = ", ".join(f"{d.full_name} ({d.specialization})" for d in doctors[:6])
        return None, None, f"Could not find doctor matching '{raw_doc}'. Available clinic doctors: {available}."

    today = timezone.localdate()
    raw_date = str(appointment_date or "").strip().lower()
    if not raw_date or raw_date == "today":
        target_date = today
    elif raw_date == "tomorrow":
        target_date = today + _td(days=1)
    else:
        try:
            target_date = _dt.strptime(raw_date[:10], "%Y-%m-%d").date()
        except ValueError:
            target_date = today
    return matched_doc, target_date, ""


def check_clinic_slot_availability(
    company: Company,
    doctor_name_or_id: str = "",
    appointment_date: Optional[str] = None,
    requested_time: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Deterministic check of doctor working days, working hours, and live booked slots.
    Returns `requested_time_available` (bool), exact `reason`, and `nearest_available_slots` (AM/PM).
    """
    try:
        from operations.clinic_ops_views import (
            _format_time_12h as _cln_fmt_12h,
            _parse_time,
            _time_to_minutes,
            get_doctor_slot_schedule,
            get_nearest_available_slots,
        )
        from operations.models import ClinicAppointment

        if not company:
            return {"success": False, "error": "Clinic tenant context is missing."}

        matched_doc, target_date, err = _resolve_clinic_doctor_and_date(company, doctor_name_or_id, appointment_date)
        if not matched_doc:
            return {"success": False, "error": err}

        schedule = get_doctor_slot_schedule(company, matched_doc, target_date)
        parsed_time = _parse_time(requested_time) if requested_time else None
        nearest = get_nearest_available_slots(schedule, parsed_time, limit=4)

        req_available = True
        reason = "Available"

        if not schedule["is_working_day"]:
            req_available = False
            next_hint = (
                f" Next available working date is {schedule['next_working_date']}."
                if schedule["next_working_date"]
                else ""
            )
            reason = f"{matched_doc.full_name} is off on {schedule['weekday']} ({schedule['date']}).{next_hint}"
        elif schedule["has_configured_hours"]:
            avail_list = schedule["available_slots"]
            if parsed_time is None:
                if not avail_list:
                    req_available = False
                    reason = f"{matched_doc.full_name} is fully booked on {schedule['date']}."
                else:
                    reason = f"{len(avail_list)} slots available during {schedule['working_hours']}."
            else:
                last_valid = _parse_time(schedule["slots"][-1]["time"]) if schedule["slots"] else None
                req_12 = _cln_fmt_12h(parsed_time)
                if (
                    parsed_time < matched_doc.start_time
                    or parsed_time >= matched_doc.end_time
                    or (last_valid and parsed_time > last_valid)
                ):
                    req_available = False
                    reason = f"Outside {matched_doc.full_name}'s hours ({schedule['working_hours']})."
                else:
                    req_min = _time_to_minutes(parsed_time)
                    slot_mins = schedule["slot_duration_minutes"]
                    booked_hit = any(
                        abs(req_min - _time_to_minutes(_parse_time(bs["time"]))) < slot_mins
                        for bs in schedule["booked_slots"]
                    )
                    if booked_hit:
                        req_available = False
                        reason = f"{req_12} is already booked for {matched_doc.full_name}."
                    else:
                        req_available = True
                        reason = f"{req_12} is available."
        elif parsed_time is not None:
            req_12 = _cln_fmt_12h(parsed_time)
            collision = (
                ClinicAppointment.objects.filter(
                    company=company,
                    doctor=matched_doc,
                    appointment_date=target_date,
                    appointment_time=parsed_time,
                )
                .exclude(status__in=[ClinicAppointment.STATUS_CANCELLED, ClinicAppointment.STATUS_NO_SHOW])
                .exists()
            )
            if collision:
                req_available = False
                reason = f"{req_12} is already booked for {matched_doc.full_name}."
            else:
                reason = f"{req_12} is available."

        return {
            "success": True,
            "doctor_id": matched_doc.id,
            "doctor_name": matched_doc.full_name,
            "room_number": matched_doc.room_number or "",
            "date": schedule["date"],
            "is_working_day": schedule["is_working_day"],
            "next_working_date": schedule["next_working_date"],
            "working_hours": schedule["working_hours"],
            "slot_duration_minutes": schedule["slot_duration_minutes"],
            "requested_time": _cln_fmt_12h(parsed_time) if parsed_time else "",
            "requested_time_available": req_available,
            "reason": reason,
            "nearest_available_slots": [s["label"] for s in nearest],
            "available_slots_24h": [s["time"] for s in nearest],
        }
    except Exception as e:
        logger.error(f"[Clinic Agent] check_clinic_slot_availability error: {e}", exc_info=True)
        return {"success": False, "error": "Could not check clinic slot availability right now."}


def book_clinic_appointment(
    company: Company,
    doctor_name_or_id: str = "",
    appointment_date: Optional[str] = None,
    patient_name: str = "",
    patient_phone: str = "",
    visit_type: str = "new",
    appointment_time: Optional[str] = None,
    service_name: str = "",
    source: str = "whatsapp",
) -> Dict[str, Any]:
    """
    Validates explicit patient full name & contact phone, resolves ClinicDoctor and optional ClinicService
    within `company`, enforces deterministic slot availability, and atomically creates a ClinicAppointment.
    """
    try:
        from django.db.models import Q
        from operations.clinic_ops_views import ClinicSlotError, _parse_time, create_clinic_appointment_atomic
        from operations.models import ClinicAppointment, ClinicService

        if not company:
            return {"success": False, "error": "Clinic tenant context is missing."}

        clean_name = str(patient_name or "").strip()
        if not clean_name or clean_name.lower() in _PLACEHOLDER_PATIENT_NAMES or len(clean_name) < 2:
            return {
                "success": False,
                "needs_patient_name": True,
                "error": "Please ask the user for the patient's full name before confirming the clinic appointment.",
            }

        clean_phone = str(patient_phone or "").strip()
        if not clean_phone:
            return {
                "success": False,
                "needs_patient_phone": True,
                "error": "Please confirm the contact phone number before confirming the clinic appointment.",
            }

        matched_doc, target_date, doc_err = _resolve_clinic_doctor_and_date(company, doctor_name_or_id, appointment_date)
        if not matched_doc:
            return {"success": False, "error": doc_err}

        matched_srv = None
        clean_srv = str(service_name or "").strip()
        if clean_srv:
            matched_srv = (
                ClinicService.objects.filter(company=company, is_active=True)
                .filter(Q(name__iexact=clean_srv) | Q(name__icontains=clean_srv))
                .first()
            )

        parsed_time = _parse_time(appointment_time) if appointment_time else None
        src = ClinicAppointment.SRC_WEB_AGENT if source == "web_agent" else ClinicAppointment.SRC_WHATSAPP

        try:
            appt = create_clinic_appointment_atomic(
                company=company,
                doctor=matched_doc,
                patient_name=clean_name,
                patient_phone=clean_phone,
                service=matched_srv,
                appointment_date=target_date,
                appointment_time=parsed_time,
                visit_type=str(visit_type or "new").strip().lower(),
                source=src,
            )
        except ClinicSlotError as se:
            return {
                "success": False,
                "error": se.message,
                "code": se.code,
                "working_hours": se.working_hours,
                "next_working_date": se.next_working_date,
                "suggested_slots": [s["label"] for s in se.suggested_slots],
                "suggested_slots_24h": [s["time"] for s in se.suggested_slots],
            }

        fee_val = int(appt.fee) if appt.fee == int(appt.fee) else float(appt.fee)
        room_str = f" in {matched_doc.room_number}" if matched_doc.room_number else ""
        time_str = f" at {_format_time_12h(appt.appointment_time)}" if appt.appointment_time else ""
        confirmation = (
            f"Appointment confirmed for {appt.patient_name} with {matched_doc.full_name} on "
            f"{appt.appointment_date.isoformat()}{time_str}. Token Number: {appt.token_number}, "
            f"Fee: Rs. {fee_val}{room_str}."
        )
        return {
            "success": True,
            "appointment_id": appt.id,
            "patient_id": appt.patient_id,
            "patient_code": appt.patient.patient_code if appt.patient else "",
            "token_number": appt.token_number,
            "doctor_name": matched_doc.full_name,
            "room_number": matched_doc.room_number or "",
            "appointment_date": appt.appointment_date.isoformat(),
            "appointment_time": _format_time_12h(appt.appointment_time) if appt.appointment_time else "",
            "fee": fee_val,
            "source": appt.source,
            "confirmation_message": confirmation,
        }
    except Exception as e:
        logger.error(f"[Clinic Agent] book_clinic_appointment error: {e}", exc_info=True)
        return {"success": False, "error": "Could not complete clinic appointment booking right now."}


def check_clinic_appointment_status(
    company: Company,
    patient_phone: str = "",
    appointment_date: Optional[str] = None,
) -> Dict[str, Any]:
    """Looks up upcoming/today ClinicAppointment rows for `company` matching `patient_phone`."""
    try:
        from operations.clinic_ops_views import _normalize_phone_digits, _parse_date
        from operations.models import ClinicAppointment

        if not company:
            return {"success": False, "error": "Clinic tenant context is missing."}

        norm = _normalize_phone_digits(patient_phone)
        if not norm:
            return {"success": True, "found": False, "appointments": [], "message": "Please share your phone number to check appointment status."}

        qs = (
            ClinicAppointment.objects.filter(company=company)
            .select_related("doctor", "patient")
            .order_by("-appointment_date", "token_number")
        )
        parsed_dt = _parse_date(appointment_date)
        if parsed_dt:
            qs = qs.filter(appointment_date=parsed_dt)
        else:
            qs = qs.filter(appointment_date__gte=timezone.localdate() - timedelta(days=1))

        matched = []
        for a in qs[:60]:
            if _normalize_phone_digits(a.patient_phone) == norm:
                matched.append({
                    "appointment_id": a.id,
                    "token_number": int(a.token_number),
                    "patient_name": a.patient_name,
                    "doctor_name": a.doctor.full_name if a.doctor else "",
                    "room_number": a.doctor.room_number if a.doctor else "",
                    "appointment_date": a.appointment_date.isoformat(),
                    "appointment_time": _format_time_12h(a.appointment_time) if a.appointment_time else "",
                    "status": a.status,
                    "status_label": a.get_status_display(),
                    "fee": float(a.fee or 0),
                })

        return {
            "success": True,
            "found": len(matched) > 0,
            "count": len(matched),
            "appointments": matched,
        }
    except Exception as e:
        logger.error(f"[Clinic Agent] check_clinic_appointment_status error: {e}", exc_info=True)
        return {"success": False, "error": "Could not check clinic appointment status right now."}


def execute_book_lab_test(
    company: Company,
    sender_phone: str,
    patient_name: str,
    test_name: str,
    scheduled_date: Optional[str] = None,
    scheduled_time: Optional[str] = None,
    notes: str = "",
) -> Dict[str, Any]:
    """Books a lab/diagnostic test strictly isolated to `company`."""
    try:
        from datetime import datetime as _dt
        from operations.models import HospitalDepartment, LabTestBooking, Patient

        clean_name = (patient_name or "").strip() or "Patient"
        clean_phone = (sender_phone or "").strip()
        clean_test = (test_name or "").strip()
        if not clean_test:
            return {"success": False, "error": "Please specify the lab or diagnostic test name."}

        # Look up catalog price if test exists in company catalog
        matched_item = (
            CatalogItem.objects.filter(company=company, is_available=True, name__icontains=clean_test).first()
        )
        price = matched_item.price if matched_item else Decimal("0.00")

        patient = None
        if clean_phone:
            patient, _ = Patient.objects.get_or_create(
                company=company,
                phone=clean_phone,
                defaults={"name": clean_name},
            )

        lab_dept = HospitalDepartment.objects.filter(
            company=company, is_active=True, ward_type=HospitalDepartment.WARD_DIAGNOSTICS
        ).first()

        parsed_date = timezone.localdate()
        if scheduled_date:
            try:
                parsed_date = _dt.strptime(str(scheduled_date).strip()[:10], "%Y-%m-%d").date()
            except ValueError:
                parsed_date = timezone.localdate()

        booking = LabTestBooking.objects.create(
            company=company,
            patient=patient,
            department=lab_dept,
            patient_name=clean_name,
            patient_phone=clean_phone,
            test_name=matched_item.name if matched_item else clean_test,
            price=price,
            scheduled_date=parsed_date,
            scheduled_time=str(scheduled_time or "").strip()[:50],
            status=LabTestBooking.STATUS_SCHEDULED,
            notes=str(notes or "").strip(),
            source="agent",
        )
        return {
            "success": True,
            "booking_number": booking.booking_number,
            "test_name": booking.test_name,
            "price": float(booking.price),
            "scheduled_date": booking.scheduled_date.isoformat() if booking.scheduled_date else "",
            "scheduled_time": booking.scheduled_time,
            "status": booking.status,
        }
    except Exception as e:
        logger.error(f"[Hospital Agent] book_lab_test error: {e}", exc_info=True)
        return {"success": False, "error": "Could not complete the lab test booking right now."}


def execute_lookup_guest_profile(company: Company, phone: str) -> Dict[str, Any]:
    """
    Looks up a returning restaurant guest's CRM profile & order history strictly
    scoped to `company` so the Website Voice/Chat Agent and WhatsApp AI Agent can
    personalize greetings and respect saved dietary preferences.
    """
    if not company or not (phone or "").strip():
        return {
            "found": False,
            "name": "",
            "is_vip": False,
            "total_orders": 0,
            "favorite_dish": "",
            "dietary_notes": "",
            "preferred_order_type": "",
        }
    from operations.restaurant_customers_views import build_returning_guest_ai_context

    guest_ctx = build_returning_guest_ai_context(company, phone)
    if not guest_ctx:
        return {
            "found": False,
            "name": "",
            "is_vip": False,
            "total_orders": 0,
            "favorite_dish": "",
            "dietary_notes": "",
            "preferred_order_type": "",
        }
    return {
        "found": True,
        "name": guest_ctx.get("name", ""),
        "is_vip": bool(guest_ctx.get("is_vip", False)),
        "total_orders": int(guest_ctx.get("total_orders", 0)),
        "favorite_dish": guest_ctx.get("favorite_dish", ""),
        "dietary_notes": guest_ctx.get("dietary_notes", ""),
        "preferred_order_type": guest_ctx.get("preferred_order_type", ""),
    }


def execute_book_table_reservation(
    company: Company,
    customer_name: str,
    customer_phone: str,
    party_size: int,
    reservation_date: Optional[str] = None,
    reservation_time: str = "20:00",
    preferred_section: Optional[str] = None,
    special_requests: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Multi-tenant AI Agent tool: checks available tables matching party_size for the
    requested date/time (90-minute conflict guard), creates a confirmed TableReservation,
    links the best-fit table, and auto-remembers the guest.

    Date safety: if `reservation_date` is omitted, relative ('today'/'aaj'/'tonight'/
    'tomorrow'/'kal'), or an outdated past date/year guessed by the LLM, it is
    automatically normalized to the current local date (or tomorrow) so bookings
    always appear under Today / All Upcoming in the owner dashboard.
    """
    from datetime import timedelta
    from operations.customer_recall_views import upsert_guest_customer
    from operations.models import RestaurantTable, TableReservation
    from operations.restaurant_floor_views import (
        find_available_table_for_party,
        parse_reservation_datetime,
    )

    clean_name = (customer_name or "").strip()
    clean_phone = (customer_phone or "").strip()
    if not clean_name or clean_name.lower() in ("valued customer", "customer", "guest"):
        return {
            "success": False,
            "error": "Please provide the guest's name before confirming the table reservation.",
        }

    try:
        size = max(1, int(party_size or 2))
    except (TypeError, ValueError):
        return {"success": False, "error": "Party size must be a valid number of guests."}

    today_local = timezone.localdate()
    raw_date_str = str(reservation_date or "").strip().lower()
    if not raw_date_str or raw_date_str in ("today", "aaj", "tonight", "now"):
        normalized_date_input = today_local
    elif raw_date_str in ("tomorrow", "kal"):
        normalized_date_input = today_local + timedelta(days=1)
    else:
        normalized_date_input = reservation_date

    try:
        res_date, res_time, reserved_at = parse_reservation_datetime(normalized_date_input, reservation_time)
    except ValueError:
        # Fallback to today if LLM passed an unparseable relative string
        try:
            res_date, res_time, reserved_at = parse_reservation_datetime(today_local, reservation_time)
        except ValueError as exc:
            return {"success": False, "error": str(exc)}

    # Guard against LLM guessing an outdated year/past date (e.g. 2023/2024)
    if res_date < today_local:
        logger.warning(
            "[AI TABLE BOOKING] LLM passed past date '%s' (< today %s); normalizing to today.",
            res_date.isoformat(),
            today_local.isoformat(),
        )
        res_date, res_time, reserved_at = parse_reservation_datetime(today_local, res_time)

    logger.info(
        "[AI TABLE BOOKING] Company='%s' (id=%s) | Guest='%s' (%s) | Party=%s | Date=%s %s | Section=%s",
        company.name,
        company.id,
        clean_name,
        clean_phone,
        size,
        res_date.isoformat(),
        res_time.strftime("%H:%M"),
        preferred_section or "any",
    )
    print(
        f"[AI TABLE BOOKING] Company='{company.name}' Guest='{clean_name}' "
        f"Party={size} Date={res_date.isoformat()} Time={res_time.strftime('%H:%M')}"
    )

    has_any_tables = RestaurantTable.objects.filter(company=company).exists()
    assigned_table = find_available_table_for_party(
        company=company,
        party_size=size,
        reserved_at=reserved_at,
        preferred_section=preferred_section,
    )
    if has_any_tables and not assigned_table:
        return {
            "success": False,
            "error": (
                f"Sorry, all tables accommodating {size} guests are already booked within 90 minutes "
                f"of {res_time.strftime('%H:%M')} on {res_date.isoformat()}. Please suggest an alternate time."
            ),
        }

    reservation = TableReservation.objects.create(
        company=company,
        table=assigned_table,
        customer_name=clean_name,
        customer_phone=clean_phone,
        party_size=size,
        reservation_date=res_date,
        reservation_time=res_time,
        reserved_at=reserved_at,
        status=TableReservation.STATUS_CONFIRMED,
        special_requests=(special_requests or "").strip(),
        source="agent",
    )

    upsert_guest_customer(company=company, name=clean_name, phone=clean_phone)

    tbl_label = assigned_table.table_number if assigned_table else "Best Available"
    logger.info(
        "[AI TABLE BOOKING] CONFIRMED reservation_id=%s | table=%s | reserved_at=%s",
        reservation.id,
        tbl_label,
        reservation.reserved_at.isoformat(),
    )
    return {
        "success": True,
        "reservation_id": reservation.id,
        "customer_name": clean_name,
        "party_size": size,
        "reservation_date": res_date.isoformat(),
        "reservation_time": res_time.strftime("%H:%M"),
        "reserved_at": reservation.reserved_at.isoformat(),
        "table_number": tbl_label,
        "status": reservation.status,
        "confirmation_message": (
            f"Reservation #{reservation.id} confirmed for {clean_name} (Party of {size}) on {res_date.isoformat()} "
            f"at {res_time.strftime('%H:%M')} — Table {tbl_label}."
        ),
    }


def execute_get_catalog_items(company: Company, search_query: Optional[str] = None) -> Dict[str, Any]:
    """
    Fetches active catalog items strictly isolated to the specified tenant company.
    Supports Grocery (`GroceryProduct`), Retail (`RetailProduct`/`RetailVariant`),
    and legacy `CatalogItem` businesses seamlessly.
    """
    try:
        cat_key = get_category_agent_config(getattr(company, "business_type", "")).get("key")
        if cat_key == "grocery":
            from operations.models import GroceryProduct
            if GroceryProduct.objects.filter(company=company, is_active=True).exists():
                gr_res = search_grocery_catalog(company=company, query=search_query or "")
                if gr_res.get("success"):
                    items_list = [
                        {
                            "id": p["product_id"],
                            "sku": p["sku"],
                            "name": p["name"],
                            "price": str(p["selling_price"]),
                            "unit": p["unit"],
                            "category": p["category"],
                            "description": p["brand"],
                            "in_stock": p["in_stock"],
                            "stock": f"{p['stock_qty']:g} {p['unit']} available" if p["in_stock"] else "OUT OF STOCK",
                            "is_perishable": p["is_perishable"],
                            "expiry_date": p["expiry_date"],
                        }
                        for p in gr_res.get("products", [])
                    ]
                    return {
                        "success": True,
                        "company_name": company.name,
                        "count": len(items_list),
                        "items": items_list,
                    }
        elif cat_key == "retail":
            from operations.models import RetailProduct
            if RetailProduct.objects.filter(company=company, is_active=True).exists():
                rt_res = search_retail_catalog(company=company, query=search_query or "")
                if rt_res.get("success"):
                    items_list = [
                        {
                            "id": p["product_id"],
                            "sku": p["sku"],
                            "name": p["name"],
                            "price": str(p["selling_price"]),
                            "category": p["category"],
                            "description": p["brand"],
                            "in_stock": p["in_stock"],
                            "stock": f"{p['stock_qty']} available" if p["in_stock"] else "OUT OF STOCK",
                            "variants": p["variants"],
                        }
                        for p in rt_res.get("products", [])
                    ]
                    return {
                        "success": True,
                        "company_name": company.name,
                        "count": len(items_list),
                        "items": items_list,
                    }

        qs = CatalogItem.objects.filter(company=company, is_available=True).select_related("category")
        if search_query and search_query.strip():
            q = search_query.strip()
            qs = qs.filter(name__icontains=q) | qs.filter(description__icontains=q)

        from operations.restaurant_inventory_views import get_out_of_stock_dish_ids
        oos_dish_ids = get_out_of_stock_dish_ids(company)

        items_list = []
        for item in qs[:40]:
            stock_info = "in stock"
            is_oos_recipe = item.id in oos_dish_ids
            if is_oos_recipe:
                stock_info = "OUT OF STOCK (ingredient depleted)"
            else:
                try:
                    inv = getattr(item, "inventory", None)
                    if inv and not inv.is_unlimited:
                        if inv.quantity <= 0:
                            # Exclude out of stock items
                            continue
                        stock_info = f"{inv.quantity} available"
                except Exception:
                    pass

            rx_required = bool(getattr(item, "requires_prescription", False))
            generic = getattr(item, "generic_name", "") or ""

            items_list.append({
                "id": item.id,
                "name": f"{item.name} [OUT OF STOCK]" if is_oos_recipe else item.name,
                "generic_name": generic,
                "price": str(item.price),
                "category": item.category.name if item.category else "General",
                "description": item.description or "",
                "modifiers_schema": getattr(item, "modifiers_schema", None) or [],
                "kitchen_station": getattr(item, "kitchen_station", "general") or "general",
                "prep_time_minutes": getattr(item, "prep_time_minutes", 15) or 15,
                "requires_prescription": rx_required,
                "in_stock": not is_oos_recipe,
                "stock": stock_info,
            })

        return {
            "success": True,
            "company_name": company.name,
            "count": len(items_list),
            "items": items_list,
        }
    except Exception as e:
        logger.error(f"[Tool: get_catalog_items] Error: {e}", exc_info=True)
        return {"success": False, "error": str(e), "items": []}


def execute_create_order(
    company: Company,
    customer_name: str,
    customer_phone: str,
    items: List[Dict[str, Any]],
    delivery_address: str,
    notes: Optional[str] = None,
    order_type: Optional[str] = None,
    table_number: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Executes a multi-tenant isolated database transaction creating Order, OrderItem,
    and OrderEvent records with inventory deduction and audit trail.
    """
    if not items:
        return {"success": False, "error": "No items provided in order request."}
    early_order_type = (order_type or Order.ORDER_TYPE_DELIVERY).strip().lower()
    if early_order_type not in (Order.ORDER_TYPE_DELIVERY, Order.ORDER_TYPE_DINE_IN, Order.ORDER_TYPE_TAKEAWAY):
        early_order_type = Order.ORDER_TYPE_DELIVERY
    if early_order_type == Order.ORDER_TYPE_DELIVERY and (not delivery_address or not delivery_address.strip()):
        return {"success": False, "error": "Delivery address is required to place a delivery order."}

    # Auto Location Fallback Validation: check against effective service areas (delivery only)
    effective_areas = get_effective_service_areas(company)
    if early_order_type == Order.ORDER_TYPE_DELIVERY and effective_areas and delivery_address:
        PAKISTAN_CITIES = [
            "Karachi", "Lahore", "Faisalabad", "Rawalpindi", "Gujranwala", "Peshawar",
            "Multan", "Islamabad", "Quetta", "Sialkot", "Hyderabad", "Bahawalpur", "Sargodha"
        ]
        addr_lower = delivery_address.lower()
        effective_lower = [a.lower() for a in effective_areas]
        for city in PAKISTAN_CITIES:
            c_low = city.lower()
            if c_low in addr_lower and not any(c_low in eff or eff in c_low for eff in effective_lower):
                return {
                    "success": False,
                    "error": f"We currently only deliver within {', '.join(effective_areas)}. Unfortunately, delivery to {city} is not available.",
                }

    clean_name = (customer_name or "").strip()
    clean_phone = (customer_phone or "").strip()
    clean_notes = (notes or "").strip()

    DISALLOWED_NAMES = {"valued customer", "customer", "guest", "unknown", "user", "client", "none", "n/a"}
    DUMMY_PHONES = {
        "03001234567", "03000000000", "03001111111", "03123456789",
        "1234567890", "923001234567", "+923001234567", "0000000000"
    }

    phone_digits = re.sub(r"\D", "", clean_phone)
    if (
        not clean_name
        or clean_name.lower() in DISALLOWED_NAMES
        or not clean_phone
        or len(phone_digits) < 10
        or clean_phone in DUMMY_PHONES
        or phone_digits in DUMMY_PHONES
        or phone_digits == "0000000000"
    ):
        return {
            "success": False,
            "error": "Cannot place order yet: missing real customer name or phone number. Politely ask the customer for their name and phone number.",
        }

    try:
        with transaction.atomic():
            subtotal = Decimal("0.00")
            resolved_items = []

            # Pre-validate and match each requested item against tenant catalog
            for raw_item in items:
                name_req = str(raw_item.get("item_name") or "").strip()
                qty_raw = raw_item.get("quantity", 1)
                try:
                    qty = Decimal(str(qty_raw))
                except Exception:
                    qty = Decimal("1")

                if qty <= 0:
                    return {"success": False, "error": f"Quantity for '{name_req}' must be at least 1."}

                # Try matching by exact name, then icontains, then reverse substring
                catalog_item = (
                    CatalogItem.objects.select_for_update()
                    .filter(company=company, is_available=True, name__iexact=name_req)
                    .first()
                )
                if not catalog_item:
                    catalog_item = (
                        CatalogItem.objects.select_for_update()
                        .filter(company=company, is_available=True, name__icontains=name_req)
                        .first()
                    )
                if not catalog_item:
                    # Reverse check: catalog item name in requested string (e.g. "Beef burger with cheese")
                    all_avail = CatalogItem.objects.select_for_update().filter(company=company, is_available=True)
                    for c_it in all_avail:
                        if c_it.name.lower() in name_req.lower():
                            catalog_item = c_it
                            break

                if not catalog_item:
                    avail_names = list(CatalogItem.objects.filter(company=company, is_available=True).values_list("name", flat=True)[:10])
                    avail_str = ", ".join(avail_names) if avail_names else "none"
                    return {
                        "success": False,
                        "error": f"Item '{name_req}' was not found in our catalog. Currently available: {avail_str}.",
                    }

                # Check inventory if tracked
                inv = Inventory.objects.select_for_update().filter(company=company, item=catalog_item).first()
                if inv and not inv.is_unlimited:
                    if qty > inv.quantity:
                        return {
                            "success": False,
                            "error": f"Insufficient stock for '{catalog_item.name}'. Only {inv.quantity} left in stock.",
                        }

                from operations.restaurant_kds_views import normalize_selected_modifiers
                item_note_text = str(raw_item.get("special_instructions") or raw_item.get("item_notes") or "").strip()
                fallback_mod_text = " ".join(
                    part for part in [name_req, item_note_text, clean_notes] if part
                )
                norm_mods, mod_delta = normalize_selected_modifiers(
                    catalog_item,
                    raw_item.get("selected_modifiers"),
                    fallback_text=fallback_mod_text,
                )
                effective_unit_price = catalog_item.price + mod_delta
                line_total = qty * effective_unit_price
                subtotal += line_total
                resolved_items.append({
                    "catalog_item": catalog_item,
                    "item_name": catalog_item.name,
                    "quantity": qty,
                    "unit_price": effective_unit_price,
                    "line_total": line_total,
                    "selected_modifiers": norm_mods,
                    "inventory": inv,
                    "notes": item_note_text,
                })

            # Consolidate general notes and item-specific special instructions into order.notes
            combined_notes_parts = []
            if clean_notes:
                combined_notes_parts.append(clean_notes)
            for r in resolved_items:
                item_instr = str(r.get("notes") or "").strip()
                if item_instr and item_instr.lower() not in clean_notes.lower():
                    combined_notes_parts.append(f"{r['item_name']}: {item_instr}")
            consolidated_notes = " | ".join(combined_notes_parts)
            from operations.restaurant_customers_views import merge_guest_dietary_notes
            consolidated_notes = merge_guest_dietary_notes(
                company=company,
                customer_phone=clean_phone,
                existing_notes=consolidated_notes,
            )

            # Create Order (apply shared delivery fee for delivery orders; Rs. 0 for dine_in / takeaway)
            clean_order_type = (order_type or Order.ORDER_TYPE_DELIVERY).strip().lower()
            if clean_order_type not in (Order.ORDER_TYPE_DELIVERY, Order.ORDER_TYPE_DINE_IN, Order.ORDER_TYPE_TAKEAWAY):
                clean_order_type = Order.ORDER_TYPE_DELIVERY
            clean_table_num = (table_number or "").strip()

            # Minimum delivery order amount guard for restaurant verticals (default Rs. 500)
            biz_type_lower = str(getattr(company, "business_type", "") or "").lower()
            is_restaurant_biz = any(
                k in biz_type_lower for k in ("restaurant", "cafe", "café", "food", "bakery", "fast food", "hotel")
            )
            min_delivery_amt = Decimal(str(getattr(company, "min_delivery_order_amount", Decimal("500.00")) or Decimal("0")))
            if clean_order_type == Order.ORDER_TYPE_DELIVERY and is_restaurant_biz and min_delivery_amt > 0 and subtotal < min_delivery_amt:
                return {
                    "success": False,
                    "error": (
                        f"Minimum order amount for delivery is Rs. {int(min_delivery_amt)}. "
                        f"Your current subtotal is Rs. {subtotal:.0f}. "
                        "Please add more items to reach the minimum or switch to Takeaway/Dine-In."
                    ),
                    "min_delivery_order_amount": float(min_delivery_amt),
                }

            from operations.views import resolve_delivery_fee
            delivery_fee = resolve_delivery_fee(
                company=company,
                delivery_address=delivery_address.strip(),
                order_type=clean_order_type,
            )
            grand_total = subtotal + delivery_fee

            order = Order.objects.create(
                company=company,
                order_type=clean_order_type,
                table_number=clean_table_num,
                customer_name=clean_name,
                customer_phone=clean_phone,
                delivery_address=delivery_address.strip() if clean_order_type == Order.ORDER_TYPE_DELIVERY else "",
                status=Order.STATUS_NEW,
                subtotal=subtotal,
                delivery_fee=delivery_fee,
                total=grand_total,
                notes=consolidated_notes,
                source="agent",
            )

            # Create OrderItems and adjust inventory
            created_items_summary = []
            for r in resolved_items:
                OrderItem.objects.create(
                    order=order,
                    item=r["catalog_item"],
                    item_name=r["item_name"],
                    quantity=r["quantity"],
                    unit_price=r["unit_price"],
                    line_total=r["line_total"],
                    selected_modifiers=r.get("selected_modifiers") or [],
                    item_notes=str(r.get("notes") or "").strip(),
                )
                if r["inventory"] and not r["inventory"].is_unlimited:
                    r["inventory"].quantity -= r["quantity"]
                    r["inventory"].save(update_fields=["quantity", "updated_at"])
                    StockMovement.objects.create(
                        company=company,
                        item=r["catalog_item"],
                        movement_type="remove",
                        quantity=r["quantity"],
                        note=f"WhatsApp Agent Order {order.order_number}",
                    )

                created_items_summary.append({
                    "name": r["item_name"],
                    "quantity": str(r["quantity"]),
                    "price": str(r["unit_price"]),
                    "line_total": str(r["line_total"]),
                    "selected_modifiers": r.get("selected_modifiers") or [],
                })

            # Audit Trail
            OrderEvent.objects.create(
                company=company,
                order=order,
                event_type="agent_order_created",
                to_status=order.status,
                note=f"Order auto-created by WhatsApp Voice/Chat Agent from {clean_phone or 'customer'}.",
            )

        from operations.customer_recall_views import upsert_guest_customer
        upsert_guest_customer(
            company=company,
            name=clean_name,
            phone=clean_phone,
            delivery_address=delivery_address.strip(),
        )

        from operations.restaurant_inventory_views import deduct_recipe_ingredients_for_order
        deduct_recipe_ingredients_for_order(order)

        from operations.restaurant_delivery_views import (
            auto_assign_delivery_order_if_enabled,
            _rider_display_name,
        )
        assigned_rider = auto_assign_delivery_order_if_enabled(order)
        assigned_rider_name = _rider_display_name(assigned_rider) if assigned_rider else ""

        logger.info(f"[Tool: create_order] Order {order.order_number} created successfully for {company.name}.")
        response_payload = {
            "success": True,
            "order_number": order.order_number,
            "status": order.status,
            "order_type": order.order_type,
            "customer_name": order.customer_name,
            "delivery_address": order.delivery_address,
            "items": created_items_summary,
            "subtotal": f"Rs. {subtotal:.2f}",
            "delivery_fee": f"Rs. {order.delivery_fee:.2f}",
            "total": f"Rs. {order.total:.2f}",
            "estimated_delivery_time": "30-45 minutes",
        }
        if assigned_rider_name:
            response_payload["assigned_rider_name"] = assigned_rider_name
        return _json_safe(response_payload)

    except Exception as e:
        logger.error(f"[Tool: create_order] Failed to create order: {e}", exc_info=True)
        return {"success": False, "error": f"Database transaction failed: {str(e)}"}


def execute_check_order_status(
    company: Company,
    customer_phone: str,
    order_number: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Queries real-time status of orders isolated to the specified tenant company.
    """
    try:
        qs = Order.objects.filter(company=company)
        if order_number and order_number.strip():
            qs = qs.filter(order_number__icontains=order_number.strip())
        elif customer_phone and customer_phone.strip():
            clean = customer_phone.strip()
            # Match last 10 digits to be resilient to country codes
            suffix = clean[-10:] if len(clean) >= 10 else clean
            qs = qs.filter(customer_phone__icontains=suffix)
        else:
            return {"found": False, "message": "No phone number or order number provided."}

        orders = list(
            qs.select_related("assigned_rider", "delivery__rider")
            .prefetch_related("items")
            .order_by("-created_at")[:5]
        )
        if not orders:
            return {
                "found": False,
                "message": "No active or past orders found for your details.",
            }

        from operations.notifications import build_rider_whatsapp_url

        history = []
        for o in orders:
            rider = getattr(o, "assigned_rider", None)
            if not rider:
                deliv = getattr(o, "delivery", None)
                rider = getattr(deliv, "rider", None) if deliv else None
            r_name = (rider.get_full_name() or rider.username or "").strip() if rider else ""
            r_phone = (getattr(rider, "phone", "") or "").strip() if rider else ""
            r_wa_url = build_rider_whatsapp_url(r_phone, o.order_number) if r_phone else ""

            row = {
                "order_number": o.order_number,
                "status": o.status,
                "status_display": o.get_status_display(),
                "total": f"Rs. {o.total:.2f}",
                "delivery_address": o.delivery_address,
                "created_at": o.created_at.strftime("%Y-%m-%d %I:%M %p"),
                "items": [f"{it.quantity}x {it.item_name}" for it in o.items.all()],
            }
            if r_name or r_phone:
                row["assigned_rider_name"] = r_name
                row["assigned_rider_phone"] = r_phone
                row["rider_whatsapp_url"] = r_wa_url
            history.append(row)

        return {
            "found": True,
            "latest_order": history[0],
            "total_orders": len(history),
            "orders": history,
        }
    except Exception as e:
        logger.error(f"[Tool: check_order_status] Error: {e}", exc_info=True)
        return {"found": False, "error": str(e)}


def execute_submit_prescription_request(
    company: Company,
    customer_phone: str,
    requested_items: str,
    customer_name: Optional[str] = None,
    notes: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Creates a pending Prescription record for pharmacist review on the Pharmacy Dashboard.
    """
    try:
        clean_name = (customer_name or "").strip() or "Valued Customer"
        clean_phone = (customer_phone or "").strip()
        items_text = (requested_items or "").strip()
        user_notes = (notes or "").strip()

        if not items_text:
            return {"success": False, "error": "Requested medicine names are required."}

        rx = Prescription.objects.create(
            company=company,
            customer_name=clean_name,
            customer_phone=clean_phone,
            requested_items_text=items_text,
            notes=user_notes,
            status=Prescription.STATUS_PENDING,
        )

        logger.info(
            f"[Tool: submit_prescription_request] Created prescription {rx.prescription_number} "
            f"for {clean_name} ({clean_phone}) at {company.name}."
        )

        return {
            "success": True,
            "prescription_number": rx.prescription_number,
            "status": "pending_pharmacist_review",
            "message": (
                f"Prescription request #{rx.prescription_number} has been registered with our licensed pharmacist. "
                "Our pharmacy team will review and confirm your order shortly via WhatsApp."
            ),
        }
    except Exception as e:
        logger.error(f"[Tool: submit_prescription_request] Error: {e}", exc_info=True)
        return {"success": False, "error": str(e)}


def execute_get_clinic_doctors(company: Company, specialty: Optional[str] = None) -> Dict[str, Any]:
    """
    Fetches active clinic doctors strictly isolated to the specified tenant company.
    """
    try:
        from operations.models import Doctor
        qs = Doctor.objects.filter(company=company, is_active=True)
        if specialty and specialty.strip():
            qs = qs.filter(specialty__icontains=specialty.strip())

        doctors_list = []
        for doc in qs:
            fee_num = int(doc.consultation_fee) if doc.consultation_fee % 1 == 0 else doc.consultation_fee
            doctors_list.append({
                "id": doc.id,
                "name": doc.name,
                "specialty": doc.specialty,
                "qualification": doc.qualification,
                "consultation_fee": f"Rs. {fee_num}",
                "available_days": doc.available_days,
                "available_hours": doc.available_hours,
            })

        logger.info(f"[Tool: get_clinic_doctors] Retrieved {len(doctors_list)} doctors for {company.name}.")
        return {
            "success": True,
            "count": len(doctors_list),
            "doctors": doctors_list,
        }
    except Exception as e:
        logger.error(f"[Tool: get_clinic_doctors] Error: {e}", exc_info=True)
        return {"success": False, "error": str(e), "doctors": []}


def execute_book_appointment(
    company: Company,
    sender_phone: str,
    patient_name: str,
    doctor_name: Optional[str] = None,
    preferred_date: Optional[str] = None,
    preferred_time: Optional[str] = None,
    reason: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Creates a pending Appointment record and ensures Patient record exists for the clinic tenant.
    """
    try:
        from datetime import datetime
        from operations.models import Doctor, Patient, Appointment

        clean_name = (patient_name or "").strip() or "Patient"
        clean_phone = (sender_phone or "").strip()
        clean_time = (preferred_time or "").strip()
        clean_reason = (reason or "").strip()

        # Find or create patient
        patient, _ = Patient.objects.get_or_create(
            company=company,
            phone=clean_phone,
            defaults={"name": clean_name}
        )
        if patient.name != clean_name and clean_name != "Patient":
            patient.name = clean_name
            patient.save(update_fields=["name", "updated_at"])

        # Match doctor by name or specialty if provided
        matched_doctor = None
        if doctor_name and doctor_name.strip():
            query = doctor_name.strip()
            matched_doctor = (
                Doctor.objects.filter(company=company, is_active=True, name__icontains=query).first()
                or Doctor.objects.filter(company=company, is_active=True, specialty__icontains=query).first()
            )

        # Parse date if provided in YYYY-MM-DD
        parsed_date = None
        if preferred_date and preferred_date.strip():
            try:
                parsed_date = datetime.strptime(preferred_date.strip(), "%Y-%m-%d").date()
            except Exception:
                parsed_date = None

        time_str = clean_time
        if not parsed_date and preferred_date and preferred_date.strip():
            time_str = f"{preferred_date.strip()} {clean_time}".strip()

        with transaction.atomic():
            apt = Appointment.objects.create(
                company=company,
                doctor=matched_doctor,
                patient=patient,
                patient_name=clean_name,
                patient_phone=clean_phone,
                appointment_date=parsed_date,
                appointment_time=time_str or "To be scheduled",
                reason=clean_reason,
                status=Appointment.STATUS_PENDING,
                source="whatsapp_ai",
            )

        doc_fee = f"Rs. {int(matched_doctor.consultation_fee)}" if matched_doctor and matched_doctor.consultation_fee else "Rs. 0"

        logger.info(
            f"[Tool: book_appointment] Created appointment {apt.appointment_number} "
            f"for {clean_name} ({clean_phone}) with {matched_doctor.name if matched_doctor else 'Unassigned'} at {company.name}."
        )

        return {
            "success": True,
            "appointment_number": apt.appointment_number,
            "patient_name": apt.patient_name,
            "doctor": matched_doctor.name if matched_doctor else "To be assigned by clinic reception",
            "specialty": matched_doctor.specialty if matched_doctor else None,
            "consultation_fee": doc_fee,
            "appointment_date": str(apt.appointment_date) if apt.appointment_date else (preferred_date or "To be scheduled"),
            "appointment_time": apt.appointment_time,
            "status": "pending",
            "message": (
                f"Appointment request #{apt.appointment_number} has been registered successfully. "
                "Our clinic reception will confirm your slot shortly via WhatsApp."
            ),
        }
    except Exception as e:
        logger.error(f"[Tool: book_appointment] Error: {e}", exc_info=True)
        return {"success": False, "error": str(e)}


def execute_submit_return_request(
    company: Company,
    sender_phone: str,
    customer_name: Optional[str] = None,
    order_number: Optional[str] = None,
    item_summary: Optional[str] = None,
    reason: Optional[str] = None,
    request_type: str = "return",
) -> Dict[str, Any]:
    """
    Submits a return or exchange request strictly scoped to the tenant company.
    Auto-associates with an existing company order if order_number or recent phone matches.
    """
    try:
        from operations.models import ReturnRequest, Order
        clean_phone = (sender_phone or "").strip()
        clean_name = (customer_name or "").strip()
        matched_order = None

        if order_number and str(order_number).strip():
            matched_order = Order.objects.filter(
                company=company,
                order_number__iexact=str(order_number).strip()
            ).first()
            if matched_order and not clean_name:
                clean_name = matched_order.customer_name
        elif clean_phone:
            # Fallback: check most recent order for phone (last 10 digits)
            suffix = clean_phone[-10:] if len(clean_phone) >= 10 else clean_phone
            matched_order = Order.objects.filter(
                company=company,
                customer_phone__icontains=suffix
            ).order_by("-created_at").first()
            if matched_order:
                order_number = matched_order.order_number
                if not clean_name:
                    clean_name = matched_order.customer_name

        req_type = "exchange" if str(request_type).strip().lower() == "exchange" else "return"
        ret = ReturnRequest.objects.create(
            company=company,
            order=matched_order,
            order_number=order_number or (matched_order.order_number if matched_order else ""),
            customer_name=clean_name or "Valued Customer",
            customer_phone=clean_phone,
            item_summary=item_summary or "",
            reason=reason or "Customer requested return/exchange via WhatsApp AI",
            request_type=req_type,
            status=ReturnRequest.STATUS_PENDING,
        )

        logger.info(
            f"[Tool: submit_return_request] Created {req_type} request {ret.return_number} "
            f"for {clean_name} ({clean_phone}) at {company.name}."
        )

        return {
            "success": True,
            "return_number": ret.return_number,
            "request_type": req_type,
            "order_number": ret.order_number,
            "status": ret.status,
            "message": (
                f"Your {req_type} request #{ret.return_number} has been submitted successfully. "
                f"Our retail team at {company.name} will review and contact you shortly."
            ),
        }
    except Exception as e:
        logger.error(f"[Tool: submit_return_request] Error: {e}", exc_info=True)
        return {"success": False, "error": str(e)}


EDITABLE_ORDER_STATUSES = {
    Order.STATUS_NEW,
    Order.STATUS_PENDING,
    Order.STATUS_CONFIRMED,
}


def _match_catalog_item_for_edit(company: Company, name_req: str) -> Optional[CatalogItem]:
    clean = str(name_req or "").strip()
    if not clean:
        return None
    item = (
        CatalogItem.objects.select_for_update()
        .filter(company=company, is_available=True, name__iexact=clean)
        .first()
    )
    if not item:
        item = (
            CatalogItem.objects.select_for_update()
            .filter(company=company, is_available=True, name__icontains=clean)
            .first()
        )
    if not item:
        for cand in CatalogItem.objects.select_for_update().filter(company=company, is_available=True):
            if cand.name.lower() in clean.lower():
                item = cand
                break
    return item


def execute_edit_active_order(
    company: Company,
    order_number: Optional[str] = None,
    customer_phone: Optional[str] = None,
    add_items: Optional[List[Dict[str, Any]]] = None,
    remove_items: Optional[List[str]] = None,
    set_quantities: Optional[List[Dict[str, Any]]] = None,
    notes: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Atomically edits an active (new/pending/confirmed) Order inside a DB transaction,
    recalculating line totals, order subtotal/total, inventory stock & StockMovements.
    Strictly blocks finalized orders (delivered, collected, completed, cancelled, etc.)
    and enforces `has_company_feature(company, "zero_wait_dispatch")`.
    """
    from companies.features import has_company_feature

    if not has_company_feature(company, "zero_wait_dispatch"):
        return {
            "success": False,
            "code": "feature_not_enabled",
            "error": "Voice order editing is not enabled for your region or plan.",
        }

    clean_ord = str(order_number or "").strip().lstrip("#")
    clean_phone = str(customer_phone or "").strip()
    add_list = add_items if isinstance(add_items, list) else []
    rem_list = [str(x).strip() for x in (remove_items or []) if str(x or "").strip()]
    qty_list = set_quantities if isinstance(set_quantities, list) else []

    if not add_list and not rem_list and not qty_list and notes is None:
        return {"success": False, "error": "Please specify items to add/remove, quantities to update, or updated notes."}

    try:
        with transaction.atomic():
            qs = Order.objects.select_for_update().filter(company=company)
            order = None
            if clean_ord:
                order = (
                    qs.filter(order_number__iexact=clean_ord).first()
                    or qs.filter(order_number__icontains=clean_ord).order_by("-created_at").first()
                )
            elif clean_phone:
                digits = re.sub(r"\D", "", clean_phone)
                suffix = digits[-10:] if len(digits) >= 10 else clean_phone
                phone_qs = qs.filter(customer_phone__icontains=suffix).order_by("-created_at")
                order = phone_qs.filter(status__in=list(EDITABLE_ORDER_STATUSES)).first() or phone_qs.first()
            else:
                return {"success": False, "error": "Please provide an order_number or customer_phone to edit an order."}

            if not order:
                return {"success": False, "error": "No matching order found for this business."}

            cur_status = str(order.status or "").strip().lower()
            if cur_status not in EDITABLE_ORDER_STATUSES:
                return {
                    "success": False,
                    "error": f"Order #{order.order_number} cannot be edited because its status is already '{order.status}'.",
                    "order_number": order.order_number,
                    "status": order.status,
                }

            order_items = list(OrderItem.objects.select_for_update().filter(order=order))
            change_log: List[str] = []

            # 1. Remove items
            for rem_name in rem_list:
                target_lower = rem_name.lower()
                matched_oi = next(
                    (
                        oi for oi in order_items
                        if oi.item_name.lower() == target_lower or target_lower in oi.item_name.lower()
                    ),
                    None,
                )
                if not matched_oi:
                    transaction.set_rollback(True)
                    return {"success": False, "error": f"Item '{rem_name}' is not in Order #{order.order_number}."}

                if matched_oi.item_id:
                    inv = Inventory.objects.select_for_update().filter(company=company, item_id=matched_oi.item_id).first()
                    if inv and not inv.is_unlimited:
                        inv.quantity += matched_oi.quantity
                        inv.save(update_fields=["quantity", "updated_at"])
                        StockMovement.objects.create(
                            company=company,
                            item_id=matched_oi.item_id,
                            movement_type="add",
                            quantity=matched_oi.quantity,
                            note=f"Voice Order Edit (Removed) #{order.order_number}",
                        )
                change_log.append(f"Removed {matched_oi.quantity}x {matched_oi.item_name}")
                order_items.remove(matched_oi)
                matched_oi.delete()

            # 2. Set explicit quantities on existing items
            for entry in qty_list:
                if not isinstance(entry, dict):
                    continue
                target_name = str(entry.get("name") or "").strip()
                if not target_name:
                    continue
                try:
                    new_qty = int(entry.get("quantity", 0))
                except (TypeError, ValueError):
                    transaction.set_rollback(True)
                    return {"success": False, "error": f"Invalid quantity for '{target_name}'."}

                if new_qty < 0:
                    transaction.set_rollback(True)
                    return {"success": False, "error": f"Quantity for '{target_name}' cannot be negative."}

                target_lower = target_name.lower()
                matched_oi = next(
                    (
                        oi for oi in order_items
                        if oi.item_name.lower() == target_lower or target_lower in oi.item_name.lower()
                    ),
                    None,
                )
                if not matched_oi:
                    transaction.set_rollback(True)
                    return {"success": False, "error": f"Item '{target_name}' was not found in Order #{order.order_number}."}

                old_qty = int(matched_oi.quantity or 0)
                delta = new_qty - old_qty
                if delta == 0:
                    continue

                if matched_oi.item_id:
                    inv = Inventory.objects.select_for_update().filter(company=company, item_id=matched_oi.item_id).first()
                    if inv and not inv.is_unlimited:
                        if delta > 0:
                            if delta > inv.quantity:
                                transaction.set_rollback(True)
                                return {
                                    "success": False,
                                    "error": f"Insufficient stock for '{matched_oi.item_name}'. Only {inv.quantity} more available.",
                                }
                            inv.quantity -= delta
                            inv.save(update_fields=["quantity", "updated_at"])
                            StockMovement.objects.create(
                                company=company,
                                item_id=matched_oi.item_id,
                                movement_type="remove",
                                quantity=delta,
                                note=f"Voice Order Edit (+{delta}) #{order.order_number}",
                            )
                        else:
                            restore_qty = abs(delta)
                            inv.quantity += restore_qty
                            inv.save(update_fields=["quantity", "updated_at"])
                            StockMovement.objects.create(
                                company=company,
                                item_id=matched_oi.item_id,
                                movement_type="add",
                                quantity=restore_qty,
                                note=f"Voice Order Edit (-{restore_qty}) #{order.order_number}",
                            )

                if new_qty == 0:
                    change_log.append(f"Removed {matched_oi.item_name}")
                    order_items.remove(matched_oi)
                    matched_oi.delete()
                else:
                    matched_oi.quantity = new_qty
                    matched_oi.line_total = Decimal(str(matched_oi.unit_price)) * Decimal(new_qty)
                    matched_oi.save(update_fields=["quantity", "line_total"])
                    change_log.append(f"{matched_oi.item_name}: {old_qty} -> {new_qty}")

            # 3. Add catalog items
            for raw_add in add_list:
                if not isinstance(raw_add, dict):
                    continue
                req_name = str(raw_add.get("name") or "").strip()
                if not req_name:
                    continue
                try:
                    add_qty = int(raw_add.get("quantity", 1) or 1)
                except (TypeError, ValueError):
                    add_qty = 1
                if add_qty <= 0:
                    transaction.set_rollback(True)
                    return {"success": False, "error": f"Quantity for '{req_name}' must be at least 1."}

                cat_item = _match_catalog_item_for_edit(company, req_name)
                if not cat_item:
                    transaction.set_rollback(True)
                    return {"success": False, "error": f"Item '{req_name}' is not available in our catalog."}

                inv = Inventory.objects.select_for_update().filter(company=company, item=cat_item).first()
                if inv and not inv.is_unlimited:
                    if add_qty > inv.quantity:
                        transaction.set_rollback(True)
                        return {
                            "success": False,
                            "error": f"Insufficient stock for '{cat_item.name}'. Only {inv.quantity} left in stock.",
                        }
                    inv.quantity -= add_qty
                    inv.save(update_fields=["quantity", "updated_at"])
                    StockMovement.objects.create(
                        company=company,
                        item=cat_item,
                        movement_type="remove",
                        quantity=add_qty,
                        note=f"Voice Order Edit (Added) #{order.order_number}",
                    )

                item_note = str(raw_add.get("special_instructions") or "").strip()
                existing_oi = next(
                    (oi for oi in order_items if oi.item_id == cat_item.id and not oi.selected_modifiers and not item_note),
                    None,
                )
                if existing_oi:
                    existing_oi.quantity += add_qty
                    existing_oi.line_total = Decimal(str(existing_oi.unit_price)) * Decimal(existing_oi.quantity)
                    existing_oi.save(update_fields=["quantity", "line_total"])
                else:
                    unit_price = Decimal(str(cat_item.price))
                    new_oi = OrderItem.objects.create(
                        order=order,
                        item=cat_item,
                        item_name=cat_item.name,
                        quantity=add_qty,
                        unit_price=unit_price,
                        line_total=unit_price * Decimal(add_qty),
                        item_notes=item_note,
                    )
                    order_items.append(new_oi)
                change_log.append(f"Added {add_qty}x {cat_item.name}")

            if not order_items:
                transaction.set_rollback(True)
                return {
                    "success": False,
                    "error": f"Order #{order.order_number} must have at least one item remaining.",
                }

            new_subtotal = sum((Decimal(str(oi.line_total)) for oi in order_items), Decimal("0.00"))
            delivery_fee = Decimal(str(order.delivery_fee or "0.00"))
            new_total = new_subtotal + delivery_fee
            order.subtotal = new_subtotal
            order.total = new_total
            update_fields = ["subtotal", "total", "updated_at"]
            if notes is not None and str(notes).strip():
                clean_note = str(notes).strip()
                order.notes = f"{order.notes} | {clean_note}".strip(" |") if order.notes else clean_note
                update_fields.append("notes")
                change_log.append("Updated notes")

            order.save(update_fields=update_fields)
            OrderEvent.objects.create(
                company=company,
                order=order,
                event_type="updated",
                from_status=order.status,
                to_status=order.status,
                note="; ".join(change_log) or "Voice order updated",
                metadata={"changes": change_log, "new_total": str(new_total)},
            )

            items_summary = [
                {
                    "name": oi.item_name,
                    "quantity": _json_safe(oi.quantity),
                    "unit_price": str(oi.unit_price),
                    "line_total": str(oi.line_total),
                }
                for oi in order_items
            ]
            return _json_safe({
                "success": True,
                "action": "order_updated",
                "order_updated": True,
                "order_reference": order.order_number,
                "order_number": order.order_number,
                "status": order.status,
                "subtotal": str(new_subtotal),
                "delivery_fee": str(delivery_fee),
                "total": str(new_total),
                "notes": order.notes or "",
                "items": items_summary,
                "changes": change_log,
                "message": f"Order #{order.order_number} updated! New total: Rs. {new_total:.2f}.",
            })
    except Exception as exc:
        logger.error(f"[Tool: edit_active_order] Error: {exc}", exc_info=True)
        return {"success": False, "error": str(exc)}


def execute_create_dispatch_ticket(
    company: Company,
    target_department: str,
    items_summary: str,
    source_department: str = "voice_agent",
    customer_name: str = "",
    customer_phone: str = "",
    priority: str = "normal",
    notes: str = "",
    order_number: Optional[str] = None,
) -> Dict[str, Any]:
    """Creates a Zero-Wait Cross-Department DispatchTicket gated by `zero_wait_dispatch`."""
    from companies.features import has_company_feature
    from operations.dispatch_views import create_dispatch_ticket_atomic

    if not has_company_feature(company, "zero_wait_dispatch"):
        return {
            "success": False,
            "code": "feature_not_enabled",
            "error": "Cross-department dispatch is not enabled for your region or plan.",
        }

    try:
        order_obj = None
        if order_number and str(order_number).strip():
            clean_ord = str(order_number).strip().lstrip("#")
            order_obj = (
                Order.objects.filter(company=company, order_number__iexact=clean_ord).first()
                or Order.objects.filter(company=company, order_number__icontains=clean_ord).order_by("-created_at").first()
            )
        ticket = create_dispatch_ticket_atomic(
            company=company,
            target_department=target_department,
            source_department=source_department or "voice_agent",
            customer_name=customer_name,
            customer_phone=customer_phone,
            items_summary=items_summary,
            notes=notes,
            priority=priority or "normal",
            order=order_obj,
        )
        return {
            "success": True,
            "ticket_code": ticket.ticket_code,
            "target_department": ticket.target_department,
            "source_department": ticket.source_department,
            "status": ticket.status,
            "priority": ticket.priority,
            "items_summary": ticket.items_summary,
            "message": f"Dispatch ticket {ticket.ticket_code} sent to {ticket.target_department}.",
        }
    except Exception as exc:
        logger.error(f"[Tool: create_dispatch_ticket] Error: {exc}", exc_info=True)
        return {"success": False, "error": str(exc)}


def execute_check_dispatch_status(
    company: Company,
    ticket_code: Optional[str] = None,
    customer_phone: Optional[str] = None,
    target_department: Optional[str] = None,
) -> Dict[str, Any]:
    """Checks DispatchTicket live statuses for the tenant when `zero_wait_dispatch` is enabled."""
    from companies.features import has_company_feature
    from operations.models import DispatchTicket

    if not has_company_feature(company, "zero_wait_dispatch"):
        return {
            "success": False,
            "code": "feature_not_enabled",
            "error": "Cross-department dispatch is not enabled for your region or plan.",
        }

    qs = DispatchTicket.objects.filter(company=company)
    if ticket_code and str(ticket_code).strip():
        qs = qs.filter(ticket_code__icontains=str(ticket_code).strip().lstrip("#"))
    elif customer_phone and str(customer_phone).strip():
        digits = re.sub(r"\D", "", str(customer_phone))
        suffix = digits[-10:] if len(digits) >= 10 else str(customer_phone).strip()
        qs = qs.filter(customer_phone__icontains=suffix)
    if target_department and str(target_department).strip():
        qs = qs.filter(target_department__iexact=str(target_department).strip())

    tickets = list(qs.order_by("-created_at")[:5])
    if not tickets:
        return {"found": False, "message": "No matching dispatch tickets found."}

    return {
        "found": True,
        "tickets": [
            {
                "ticket_code": t.ticket_code,
                "target_department": t.target_department,
                "status": t.status,
                "priority": t.priority,
                "items_summary": t.items_summary,
                "customer_name": t.customer_name,
            }
            for t in tickets
        ],
    }


_ORDER_EDIT_PHRASES = (
    "isi order",
    "mere order",
    "mere isi order",
    "this order",
    "same order",
    "existing order",
    "current order",
    "my order",
    "order mein",
    "order me",
    "note mein",
    "notes mein",
    "edit order",
    "edit my order",
    "update order",
    "update my order",
    "modify order",
    "change order",
    "change my order",
    "add to my order",
    "remove from my order",
    "order update",
    "order edit",
    "order change",
    "likh do",
    "shamil kar",
    "hata do",
    "nikal do",
)

_NEW_ORDER_EXPLICIT_PHRASES = (
    "new order",
    "another order",
    "separate order",
    "second order",
    "naya order",
    "alag order",
    "doosra order",
)

_CONFIRMATION_WORDS = {
    "yes",
    "yes confirm",
    "yes confirm it",
    "yes confirming",
    "confirm",
    "confirming",
    "confirmed",
    "hanjee",
    "hanjee krden",
    "haan",
    "han",
    "ji",
    "ji kar dein",
    "kar dein",
    "kar do",
    "krden",
    "ok",
    "okay",
    "done",
    "sure",
    "theek hai",
    "thik hai",
    "go ahead",
    "please do",
    "bhej do",
}


def _is_explicit_confirmation(message_text: str) -> bool:
    clean = re.sub(r"[^\w\s]", " ", str(message_text or "").lower()).strip()
    clean = re.sub(r"\s+", " ", clean)
    if not clean:
        return False
    if clean in _CONFIRMATION_WORDS:
        return True
    tokens = clean.split()
    if len(tokens) <= 5 and any(tok in ("yes", "confirm", "confirming", "hanjee", "haan", "ok", "okay", "done", "krden") for tok in tokens):
        return True
    return False


def _find_recent_editable_order(
    company: Optional[Company],
    sender_phone: str = "",
    conversation_obj: Optional[Any] = None,
) -> Optional[Order]:
    if not company:
        return None
    editable_list = list(EDITABLE_ORDER_STATUSES)

    # 1. Check conversation history metadata OR text for order reference first
    if conversation_obj is not None:
        try:
            recent_msgs = conversation_obj.messages.order_by("-created_at", "-id")[:15]
            for m in recent_msgs:
                meta = m.metadata if isinstance(m.metadata, dict) else {}
                summary = meta.get("order_summary") if isinstance(meta.get("order_summary"), dict) else {}
                ord_num = (summary.get("order_number") or summary.get("order_reference") or "").strip()
                if ord_num:
                    matched = Order.objects.filter(
                        company=company,
                        order_number__iexact=ord_num,
                        status__in=editable_list,
                    ).prefetch_related("items").first()
                    if matched:
                        return matched
                # Fallback regex in assistant text for #RA-... or #ORD-...
                content_txt = str(getattr(m, "content", "") or "")
                for match_code in re.findall(r"#?((?:RA|ORD)-[A-Za-z0-9-]+)", content_txt):
                    matched = Order.objects.filter(
                        company=company,
                        order_number__iexact=match_code.strip(),
                        status__in=editable_list,
                    ).prefetch_related("items").first()
                    if matched:
                        return matched
        except Exception:
            pass

    # 2. Fallback: look up recent active editable order by phone (past 6 hours)
    raw_phone = str(sender_phone or "").strip()
    if not raw_phone and conversation_obj is not None:
        raw_phone = str(getattr(conversation_obj, "customer_phone", "") or "").strip()
    if raw_phone and raw_phone not in DUMMY_PHONES:
        digits = re.sub(r"\D", "", raw_phone)
        suffix = digits[-10:] if len(digits) >= 10 else raw_phone
        if len(suffix) >= 7:
            cutoff = timezone.now() - timedelta(hours=6)
            return (
                Order.objects.filter(
                    company=company,
                    customer_phone__icontains=suffix,
                    status__in=editable_list,
                    created_at__gte=cutoff,
                )
                .prefetch_related("items")
                .order_by("-created_at")
                .first()
            )
    return None


def _detect_order_edit_context(
    message_text: str,
    history_messages: Optional[List[Dict[str, Any]]] = None,
    active_order: Optional[Order] = None,
) -> bool:
    if not active_order:
        return False
    low_msg = str(message_text or "").lower()
    if any(p in low_msg for p in _NEW_ORDER_EXPLICIT_PHRASES):
        return False
    if any(p in low_msg for p in _ORDER_EDIT_PHRASES):
        return True
    if any(p in low_msg for p in ("to your order", "to my order", "from my order", "add note", "with note")):
        return True
    ord_ref = str(getattr(active_order, "order_number", "") or "").lower()
    if ord_ref and ord_ref in low_msg and any(w in low_msg for w in ("add", "remove", "note", "edit", "update", "change", "kar", "extra")):
        return True

    # If user just replied with short confirmation ("Yes, confirm it."), inspect recent turns
    if _is_explicit_confirmation(message_text) and history_messages:
        for h in history_messages[-4:]:
            h_low = str((h or {}).get("content") or "").lower()
            if any(p in h_low for p in _NEW_ORDER_EXPLICIT_PHRASES):
                return False
            if any(p in h_low for p in _ORDER_EDIT_PHRASES):
                return True
            if any(
                p in h_low
                for p in (
                    "to your order",
                    "from your order",
                    "to my order",
                    "from my order",
                    "confirm the update",
                    "confirm this update",
                    "update your order",
                    "updated order",
                    "modify your order",
                    "add to order",
                    "note on your order",
                    "i will add",
                    "i'll add",
                    "i will remove",
                    "i'll remove",
                    "i will update",
                    "i'll update",
                    "adding ",
                )
            ):
                return True
            if ord_ref and ord_ref in h_low and any(
                w in h_low for w in ("update", "updated", "edit", "modify", "add", "added", "remove", "note", "notes", "confirm")
            ):
                return True
    return False


_HALLUCINATED_ORDER_UPDATE_PATTERNS = (
    "order is updated",
    "order is now updated",
    "order has been updated",
    "order update is confirmed",
    "order update confirmed",
    "updated your order",
    "i have updated your order",
    "i've updated your order",
    "i've added",
    "i have added",
    "order update kar diya",
    "order change kar diya",
)


def _reply_claims_order_updated(reply_text: str) -> bool:
    low = str(reply_text or "").strip().lower()
    if not low:
        return False
    if any(p in low for p in _HALLUCINATED_ORDER_UPDATE_PATTERNS):
        return True
    if ("added" in low or "removed" in low or "updated" in low) and ("to your order" in low or "from your order" in low or "your order" in low):
        if not any(q in low for q in ("?", "would you like", "shall i", "please confirm", "let me confirm")):
            return True
    return False


def _reroute_create_order_args_to_edit(
    company: Company,
    active_order: Order,
    fn_args: Dict[str, Any],
) -> Dict[str, Any]:
    """
    When the LLM mistakenly calls `create_order` during an active order modification
    flow, translate its arguments safely into `execute_edit_active_order` on `active_order`
    so no duplicate Order record is ever created.
    """
    existing_items = list(active_order.items.all())
    existing_by_name = {oi.item_name.strip().lower(): oi for oi in existing_items}

    add_items: List[Dict[str, Any]] = []
    set_quantities: List[Dict[str, Any]] = []

    for raw_item in (fn_args.get("items") or []):
        if not isinstance(raw_item, dict):
            continue
        req_name = str(raw_item.get("item_name") or raw_item.get("name") or "").strip()
        if not req_name:
            continue
        try:
            qty = int(raw_item.get("quantity", 1) or 1)
        except (TypeError, ValueError):
            qty = 1
        instr = str(raw_item.get("special_instructions") or raw_item.get("item_notes") or "").strip()

        req_low = req_name.lower()
        matched_oi = existing_by_name.get(req_low)
        if not matched_oi:
            for k, oi in existing_by_name.items():
                if req_low in k or k in req_low:
                    matched_oi = oi
                    break

        if matched_oi:
            # If the LLM re-sent all existing items with the same qty, do NOT add duplicates
            if qty != int(matched_oi.quantity or 0):
                set_quantities.append({"name": matched_oi.item_name, "quantity": qty})
        else:
            entry: Dict[str, Any] = {"name": req_name, "quantity": qty}
            if instr:
                entry["special_instructions"] = instr
            add_items.append(entry)

    note_arg = str(fn_args.get("notes") or "").strip()
    existing_notes_low = str(active_order.notes or "").lower()
    notes_to_apply = note_arg if (note_arg and note_arg.lower() not in existing_notes_low) else None

    if not add_items and not set_quantities and not notes_to_apply:
        return _json_safe({
            "success": True,
            "action": "order_updated",
            "order_updated": True,
            "order_reference": active_order.order_number,
            "order_number": active_order.order_number,
            "status": active_order.status,
            "subtotal": str(active_order.subtotal),
            "delivery_fee": str(active_order.delivery_fee),
            "total": str(active_order.total),
            "notes": active_order.notes or "",
            "items": [
                {
                    "name": oi.item_name,
                    "quantity": _json_safe(oi.quantity),
                    "unit_price": str(oi.unit_price),
                    "line_total": str(oi.line_total),
                }
                for oi in existing_items
            ],
            "changes": [],
            "message": f"Order #{active_order.order_number} is already up to date. Total: Rs. {active_order.total:.2f}.",
        })

    return execute_edit_active_order(
        company=company,
        order_number=active_order.order_number,
        add_items=add_items or None,
        set_quantities=set_quantities or None,
        notes=notes_to_apply,
    )


def _extract_edit_payload_from_history(
    company: Company,
    message_text: str,
    history_messages: List[Dict[str, Any]],
    active_order: Order,
) -> Optional[Dict[str, Any]]:
    """
    Deterministic fallback parser when customer confirms a previously stated
    order edit ("Yes, confirm it.") and the LLM skips calling `edit_active_order`.
    Inspects both recent user edit turns and the assistant's edit proposal turn,
    stopping before prior order-creation confirmation turns.
    """
    candidate_texts: List[str] = [str(message_text or "")]
    for h in reversed(history_messages[-6:]):
        txt = str((h or {}).get("content") or "").strip()
        if not txt:
            continue
        low_h = txt.lower()
        # Stop walking further back once we hit an earlier order creation confirmation
        if (h or {}).get("role") == "assistant" and any(
            marker in low_h for marker in ("is confirmed", "placed your order", "has been placed")
        ):
            break
        candidate_texts.append(txt)
        if (h or {}).get("role") == "user" and (
            any(p in low_h for p in _ORDER_EDIT_PHRASES)
            or any(p in low_h for p in ("to your order", "to my order", "from my order", "add ", "remove "))
        ):
            break

    combined_text = " ".join(candidate_texts)
    low_txt = combined_text.lower()

    is_removal = any(w in low_txt for w in ("remove ", "hata do", "hatado", "nikal do", "delete ")) and "add " not in low_txt
    existing_item_names = {
        oi.item_name.strip().lower()
        for oi in active_order.items.all()
        if oi.item_name
    }

    word_qty_map = {"ek": 1, "aik": 1, "one": 1, "a": 1, "an": 1, "do": 2, "two": 2, "teen": 3, "three": 3}
    add_items: List[Dict[str, Any]] = []
    remove_items: List[str] = []
    catalog_items = list(CatalogItem.objects.filter(company=company, is_available=True).only("id", "name"))
    for cat in catalog_items:
        cname_low = cat.name.strip().lower()
        if not cname_low or cname_low not in low_txt:
            continue

        if is_removal:
            remove_items.append(cat.name)
            continue

        # If this catalog item is already in the active order, only re-add if explicitly prefixed with add/more/extra
        explicit_add_match = re.search(
            rf"\b(?:add|more|extra|aur)\s+(?:(\d+|ek|aik|one|a|an|do|two|teen|three)\s+)?{re.escape(cname_low)}",
            low_txt,
        )
        if cname_low in existing_item_names and not explicit_add_match:
            continue

        qty = 1
        m = re.search(rf"\b(\d+|ek|aik|one|do|two|teen|three)\s+{re.escape(cname_low)}", low_txt)
        if explicit_add_match and explicit_add_match.group(1):
            tok = explicit_add_match.group(1)
            qty = int(tok) if tok.isdigit() else word_qty_map.get(tok, 1)
        elif m:
            tok = m.group(1)
            qty = int(tok) if tok.isdigit() else word_qty_map.get(tok, 1)
        add_items.append({"name": cat.name, "quantity": qty})

    notes_match = re.search(
        r"(?:note\s+mein(?:\s+likh\s+do)?(?:\s+ke)?|add\s+note|with\s+note|notes?\s*[:\-])\s*(.+)$",
        combined_text,
        flags=re.IGNORECASE,
    )
    notes_val = notes_match.group(1).strip(" .") if notes_match else None
    if not add_items and not remove_items and not notes_val:
        return None

    return execute_edit_active_order(
        company=company,
        order_number=active_order.order_number,
        add_items=add_items or None,
        remove_items=remove_items or None,
        notes=notes_val,
    )


def _format_tool_confirmation_reply(
    tool_name: str,
    tool_result: Dict[str, Any],
    is_voice_note: bool = False,
) -> Optional[str]:
    if not isinstance(tool_result, dict) or not tool_result.get("success"):
        return None

    ord_num = tool_result.get("order_number") or tool_result.get("order_reference") or ""
    total_val = tool_result.get("total") or tool_result.get("total_amount")

    def _fmt_total(val: Any) -> str:
        try:
            num = float(val)
            return f"Rs. {int(num) if num == int(num) else f'{num:.2f}'}"
        except Exception:
            return f"Rs. {val}"

    if tool_name == "edit_active_order" or tool_result.get("order_updated"):
        changes = [str(c) for c in (tool_result.get("changes") or []) if c]
        changes_txt = f" ({', '.join(changes)})" if changes else ""
        total_txt = f" Updated total is {_fmt_total(total_val)}." if total_val is not None else ""
        if is_voice_note:
            return f"Order {ord_num} has been updated{changes_txt}.{total_txt}".strip()
        return f"Order *#{ord_num}* has been updated{changes_txt}.{total_txt}".strip()

    if tool_name in ("create_order", "create_pharmacy_order", "create_retail_order", "create_grocery_order") and ord_num:
        total_txt = f" Total is {_fmt_total(total_val)}." if total_val is not None else ""
        if is_voice_note:
            return f"Your order {ord_num} is confirmed.{total_txt} Thank you for ordering with us.".strip()
        return f"Your order *#{ord_num}* is confirmed!{total_txt} Thank you for ordering with us.".strip()

    if tool_name == "create_dispatch_ticket" and tool_result.get("ticket_code"):
        return f"Dispatch ticket {tool_result['ticket_code']} has been sent to {tool_result.get('target_department', 'the department')}."

    if tool_result.get("message"):
        return str(tool_result["message"])
    return None


def _serialize_assistant_tool_message(response_msg: Any, tool_calls: Any) -> Dict[str, Any]:
    serialized_calls = []
    for tc in (tool_calls or []):
        fn = getattr(tc, "function", None)
        serialized_calls.append({
            "id": str(getattr(tc, "id", "") or "call_1"),
            "type": "function",
            "function": {
                "name": str(getattr(fn, "name", "") or ""),
                "arguments": str(getattr(fn, "arguments", "{}") or "{}"),
            },
        })
    return {
        "role": "assistant",
        "content": getattr(response_msg, "content", None) or "",
        "tool_calls": serialized_calls,
    }



# ============================================================================
# Business Context & Prompt Building (Multi-Tenant Hardened)
# ============================================================================

def get_effective_service_areas(company: Optional[Company]) -> List[str]:
    """
    Returns active ServiceArea cities. If no ServiceArea is configured, automatically
    falls back to the company's registered locations or address so orders are accepted within that city.
    """
    if not company:
        return []
    try:
        zones = list(company.service_areas.filter(is_active=True).exclude(city="").values_list("city", flat=True))
        if zones:
            return list(dict.fromkeys([z.strip() for z in zones if z and z.strip()]))

        # Fallback 1: BusinessLocation city
        loc_cities = list(company.locations.filter(is_active=True).exclude(city="").values_list("city", flat=True))
        if loc_cities:
            return list(dict.fromkeys([c.strip() for c in loc_cities if c and c.strip()]))

        # Fallback 2: Company address
        if company.address and company.address.strip():
            addr = company.address.strip()
            matched = [c for c in PAKISTAN_CITIES if c.lower() in addr.lower()]
            if matched:
                return matched
            segments = [s.strip() for s in addr.split(",") if s.strip()]
            countries = {"pakistan", "pk", "usa", "us", "uk", "uae", "canada"}
            cities = [s for s in segments if s.lower() not in countries]
            if cities:
                return [cities[0]]
            return [addr]
    except Exception:
        pass
    return []


def get_business_context_for_company(company: Optional[Company]) -> Dict[str, Any]:
    """
    Constructs the grounded tenant business context (company, catalog, FAQs, hours)
    for a given Company model instance.
    """
    context = {
        "company": company,
        "company_id": company.id if company else None,
        "is_configured": bool(company),
        "business_name": (company.name if company else "Rides AI Store") or "Our Store",
        "greeting": (company.agent_greeting if company else "") or (f"Welcome to {company.name}!" if company else "Welcome to our store!"),
        "tone": (company.agent_tone if company else "") or "friendly and helpful",
        "phone": (company.phone or company.agent_support_phone if company else "") or "",
        "address": (company.address if company else "") or "",
        "business_type": (company.business_type if company else "") or "restaurant",
        "enable_upselling": bool(getattr(company, "enable_upselling", True)) if company else False,
        "upsell_candidates": [],
        "catalog": [],
        "grocery_catalog": [],
        "retail_catalog": [],
        "knowledge": [],
        "hours": [],
    }

    if not company:
        return context

    try:
        # Fetch active catalog items (up to 40) & flag recipe out-of-stock dishes
        from operations.restaurant_inventory_views import get_out_of_stock_dish_ids
        oos_dish_ids = get_out_of_stock_dish_ids(company)
        items = list(
            CatalogItem.objects.filter(company=company, is_available=True)
            .values("id", "name", "price", "description", "modifiers_schema")[:40]
        )
        for it in items:
            it["is_out_of_stock"] = it["id"] in oos_dish_ids
        context["catalog"] = items
        if context["enable_upselling"]:
            context["upsell_candidates"] = get_upsell_suggestions(company, ordered_item_names=[], max_suggestions=3)

        cat_key = get_category_agent_config(context["business_type"]).get("key")
        if cat_key == "grocery":
            from operations.models import GroceryProduct
            today_local = timezone.localdate()
            gr_qs = GroceryProduct.objects.filter(company=company, is_active=True).order_by("category", "name")[:50]
            gr_items = []
            for gp in gr_qs:
                if gp.is_perishable and gp.expiry_date and gp.expiry_date < today_local:
                    continue
                qty_f = float(gp.stock_qty or 0)
                gr_items.append({
                    "id": gp.id,
                    "sku": gp.sku,
                    "name": gp.name,
                    "brand": gp.brand or "",
                    "category": gp.get_category_display(),
                    "unit": gp.unit,
                    "selling_price": float(gp.selling_price or 0),
                    "stock_qty": qty_f,
                    "in_stock": qty_f > 0,
                    "is_perishable": bool(gp.is_perishable),
                    "expiry_date": gp.expiry_date.isoformat() if gp.expiry_date else None,
                    "aisle_location": gp.aisle_location or "",
                })
            context["grocery_catalog"] = gr_items
        elif cat_key == "retail":
            from operations.models import RetailProduct
            from operations.retail_views import _variant_label
            rt_qs = (
                RetailProduct.objects.filter(company=company, is_active=True)
                .prefetch_related("variants")
                .order_by("category", "name")[:50]
            )
            rt_items = []
            for rp in rt_qs:
                active_vars = [v for v in rp.variants.all() if v.is_active]
                eff_stock = (
                    sum(int(v.stock_qty or 0) for v in active_vars)
                    if (rp.has_variants or active_vars)
                    else int(rp.stock_qty or 0)
                )
                rt_items.append({
                    "id": rp.id,
                    "sku": rp.sku,
                    "name": rp.name,
                    "brand": rp.brand or "",
                    "category": rp.get_category_display(),
                    "description": rp.description or "",
                    "selling_price": float(rp.selling_price or 0),
                    "stock_qty": eff_stock,
                    "in_stock": eff_stock > 0,
                    "variants": [
                        {
                            "label": _variant_label(v),
                            "stock_qty": int(v.stock_qty or 0),
                            "price": float(v.price_override if v.price_override is not None else rp.selling_price or 0),
                        }
                        for v in active_vars
                    ],
                })
            context["retail_catalog"] = rt_items

        # Fetch approved FAQs and business knowledge
        faqs = list(
            BusinessKnowledge.objects.filter(company=company, is_active=True, is_approved=True)
            .values("title", "content", "entry_type")[:40]
        )
        context["knowledge"] = faqs

        # Fetch operating hours
        hours = list(
            BusinessHours.objects.filter(company=company)
            .values("day_of_week", "opens_at", "closes_at", "is_closed")
        )
        context["hours"] = hours

        # Fetch active delivery service areas / zones & standard delivery fee
        context["delivery_zones"] = get_effective_service_areas(company)
        try:
            from operations.views import resolve_delivery_fee
            context["delivery_fee"] = float(resolve_delivery_fee(company=company, order_type="delivery"))
        except Exception:
            context["delivery_fee"] = 0.0

        # Fetch hospital departments/wards if this is a hospital vertical
        if get_category_agent_config(context["business_type"]).get("key") == "hospital":
            from operations.models import HospitalDepartment
            context["hospital_departments"] = list(
                HospitalDepartment.objects.filter(company=company, is_active=True)
                .values("name", "ward_type", "total_beds", "available_beds", "is_24_7", "floor_or_location")[:20]
            )
    except Exception as e:
        logger.warning(f"[WhatsApp Agent] Could not load DB business context for company {company.id}: {e}", exc_info=True)

    return context


def _get_business_context(phone_number_id: str) -> Dict[str, Any]:
    """
    Retrieves the tenant business context (company, catalog, FAQs, hours)
    matching the destination WhatsApp phone_number_id.

    STRICT MULTI-TENANT RULE:
    If phone_number_id does not map to a registered Company, returns is_configured=False
    and company=None. NEVER falls back to random Company.objects.first()!
    """
    try:
        cfg = get_config_by_phone_number_id(phone_number_id)
        company = None
        if cfg and cfg.get("company_id"):
            try:
                company = Company.objects.filter(pk=cfg["company_id"]).first()
            except Exception:
                company = None

        if not company:
            # Check if phone_number_id matches an Evolution API instance_name
            company = Company.objects.filter(whatsapp_instance_name=phone_number_id).first()

        # Fail closed: Do NOT fallback to random Company.objects.first()
        if not company:
            logger.warning(
                f"[WhatsApp Agent] Destination phone_number_id '{phone_number_id}' "
                "is not associated with any registered business. Failing closed."
            )
            return get_business_context_for_company(None)

        return get_business_context_for_company(company)

    except Exception as e:
        logger.warning(f"[WhatsApp Agent] Could not load DB business context: {e}", exc_info=True)
        return get_business_context_for_company(None)


_DAY_FULL_NAMES = {
    "mon": "Monday",
    "tue": "Tuesday",
    "wed": "Wednesday",
    "thu": "Thursday",
    "fri": "Friday",
    "sat": "Saturday",
    "sun": "Sunday",
}


def _format_time_12h(time_obj) -> str:
    """Formats a datetime.time (e.g. 09:00 -> '9:00 AM', 14:00 -> '2:00 PM') cross-platform."""
    if not time_obj:
        return ""
    hour = time_obj.hour
    minute = time_obj.minute
    ampm = "PM" if hour >= 12 else "AM"
    hour12 = hour % 12 or 12
    return f"{hour12}:{minute:02d} {ampm}"


def _format_opd_schedules_natural(scheds) -> str:
    """Groups days sharing identical start/end times into natural spoken English."""
    if not scheds:
        return "by appointment"
    from collections import OrderedDict
    grouped = OrderedDict()
    for s in scheds:
        slot = f"{_format_time_12h(s.start_time)} to {_format_time_12h(s.end_time)}"
        day_name = _DAY_FULL_NAMES.get(str(s.day_of_week).lower()[:3], str(s.day_of_week).capitalize())
        grouped.setdefault(slot, [])
        if day_name not in grouped[slot]:
            grouped[slot].append(day_name)

    chunks = []
    for slot, days in grouped.items():
        if len(days) == 1:
            day_phrase = days[0]
        elif len(days) == 2:
            day_phrase = f"{days[0]} and {days[1]}"
        else:
            day_phrase = ", ".join(days[:-1]) + f", and {days[-1]}"
        chunks.append(f"{day_phrase} from {slot}")
    return "; ".join(chunks)


def build_hospital_doctors_ai_context(company) -> str:
    """
    Formats active HospitalDoctor records & weekly OPD schedules for `company`
    into a concise live prompt section for WhatsApp & Website Voice AI.
    """
    if not company:
        return ""
    try:
        from operations.models import HospitalDoctor
        from operations.hospital_views import DAY_ORDER

        docs = list(
            HospitalDoctor.objects.filter(company=company, is_active=True)
            .select_related("department")
            .prefetch_related("schedules")
            .order_by("full_name")[:40]
        )
        if not docs:
            return ""
        lines = []
        for doc in docs:
            dept_str = f" | Dept: {doc.department.name}" if doc.department else ""
            qual_str = f" ({doc.qualification})" if doc.qualification else ""
            spec_str = f" — {doc.specialization}" if doc.specialization else ""
            fee_str = f" | Fee: Rs. {float(doc.consultation_fee or 0):.0f}"
            room_str = f" | Room: {doc.room_number}" if doc.room_number else ""
            status_tag = (
                " [ON LEAVE]"
                if doc.availability_status == HospitalDoctor.STATUS_ON_LEAVE
                else f" [{doc.get_availability_status_display()}]"
            )
            scheds = sorted(
                list(doc.schedules.filter(is_active=True)),
                key=lambda s: (DAY_ORDER.get(s.day_of_week, 9), s.start_time),
            )
            if scheds:
                sched_str = ", ".join(
                    f"{_DAY_FULL_NAMES.get(str(s.day_of_week).lower()[:3], s.day_of_week.title())} "
                    f"{_format_time_12h(s.start_time)}-{_format_time_12h(s.end_time)}"
                    for s in scheds
                )
                timing_part = f" | OPD: {sched_str}"
            else:
                timing_part = ""
            lines.append(f"• {doc.full_name}{qual_str}{spec_str}{dept_str}{fee_str}{room_str}{status_tag}{timing_part}")
        return (
            "\nHOSPITAL DOCTORS & OPD SCHEDULE (LIVE DIRECTORY):\n"
            + "\n".join(lines)
            + "\n- Answer doctor availability, consultation fees (in Rs.), rooms, and OPD timings strictly from this live directory. "
            "If a doctor is marked [ON LEAVE], clearly inform the patient.\n"
        )
    except Exception:
        return ""


def _build_system_prompt(
    customer_name: str,
    context: Dict[str, Any],
    is_voice_note: bool = False,
    has_prior_history: bool = False,
    sender_phone: str = "",
    customer_address: str = "",
) -> str:
    """
    Constructs a detailed grounding system prompt for the LLM using tenant metadata,
    catalog items, operating hours, business knowledge, and tool-calling directives.
    """
    biz_name = context.get("business_name") or "our store"
    greeting = context.get("greeting") or f"Welcome to {biz_name}!"
    tone = context.get("tone") or "friendly and helpful"
    phone = context.get("phone") or "our support team"
    address = context.get("address") or "our store location"
    delivery_zones_list = context.get("delivery_zones", [])
    delivery_zones_str = ", ".join(delivery_zones_list) if delivery_zones_list else (address or "our local delivery area")
    std_delivery_fee = float(context.get("delivery_fee") or 0)
    delivery_fee_line = (
        f"Rs. {std_delivery_fee:.0f} (applies to Delivery orders — ALWAYS include this Rs. {std_delivery_fee:.0f} delivery charge when quoting delivery totals; Rs. 0 for Dine-In / Takeaway)"
        if std_delivery_fee > 0
        else "Free delivery (Rs. 0)"
    )
    company_obj_ctx = context.get("company")
    min_del_amt = float(getattr(company_obj_ctx, "min_delivery_order_amount", 500) or 500)
    min_delivery_line = (
        f"\n- Minimum Delivery Order: Rs. {min_del_amt:.0f} (applies to Delivery orders only — if a delivery subtotal is below Rs. {min_del_amt:.0f}, politely ask the customer to add another item or switch to Takeaway/Dine-In)"
        if get_category_agent_config(context.get("business_type") or "restaurant").get("key") == "restaurant" and min_del_amt > 0
        else ""
    )

    # Category profile resolution
    biz_type = context.get("business_type") or "restaurant"
    cat_cfg = get_category_agent_config(biz_type)
    role_desc = cat_cfg["role_desc"]
    catalog_header = cat_cfg["catalog_header"]
    category_instructions = cat_cfg["instructions"]

    # Format catalog items (vertical-aware for Grocery, Retail, and Restaurant/General)
    catalog_lines = []
    if cat_cfg.get("key") == "grocery" and context.get("grocery_catalog"):
        for gp in context["grocery_catalog"]:
            p_val = float(gp.get("selling_price") or 0)
            price_txt = f"Rs. {int(p_val)}" if p_val == int(p_val) else f"Rs. {p_val:.2f}"
            qty_f = float(gp.get("stock_qty") or 0)
            stock_tag = f"Stock: {qty_f:g} {gp.get('unit', 'unit')} [In Stock]" if qty_f > 0 else "[OUT OF STOCK]"
            catalog_lines.append(
                f"• {gp['name']} (SKU: {gp.get('sku', '')}) — {price_txt} / {gp.get('unit', 'unit')} | {stock_tag}"
            )
        catalog_str = (
            "\n".join(catalog_lines)
            + "\n\n[LIVE GROCERY CATALOG RULE]: All items above are LIVE from this mart's PostgreSQL inventory. "
            "NEVER say an in-stock item listed above is unavailable or out of stock. "
            "Always call `search_grocery_catalog` to double-check items or Roman Urdu names (e.g. tamatar=Tomatoes, anday=Eggs, pyaz=Onions, doodh=Milk, chawal=Rice, atta=Flour), "
            "and use `create_grocery_order` to place orders."
        )
    elif cat_cfg.get("key") == "retail" and context.get("retail_catalog"):
        for rp in context["retail_catalog"]:
            p_val = float(rp.get("selling_price") or 0)
            price_txt = f"Rs. {int(p_val)}" if p_val == int(p_val) else f"Rs. {p_val:.2f}"
            qty_i = int(rp.get("stock_qty") or 0)
            stock_tag = f"Stock: {qty_i} [In Stock]" if qty_i > 0 else "[OUT OF STOCK]"
            var_parts = [f"{v['label']} ({v['stock_qty']})" for v in (rp.get("variants") or []) if v.get("label")]
            var_str = f" | Variants: {', '.join(var_parts)}" if var_parts else ""
            catalog_lines.append(
                f"• {rp['name']} (SKU: {rp.get('sku', '')}) — {price_txt} | {stock_tag}{var_str}"
            )
        catalog_str = (
            "\n".join(catalog_lines)
            + "\n\n[LIVE RETAIL CATALOG RULE]: All products and variants above are LIVE from this store's inventory. "
            "NEVER say an in-stock product or variant listed above is unavailable. "
            "Always call `search_retail_catalog` to verify live variant stock and `create_retail_order` to place orders."
        )
    else:
        for item in context.get("catalog", []):
            price = f"Rs. {float(item['price']):.2f}" if item.get("price") else "Price on request"
            desc = f" - {item['description']}" if item.get("description") else ""
            mod_parts = []
            for grp in (item.get("modifiers_schema") or []):
                if not isinstance(grp, dict):
                    continue
                grp_name = grp.get("group") or grp.get("name") or "Options"
                opts = []
                for opt in (grp.get("options") or []):
                    if isinstance(opt, dict) and opt.get("name"):
                        op_price = float(opt.get("price") or 0)
                        opts.append(f"{opt['name']} (+Rs. {op_price:.0f})" if op_price > 0 else f"{opt['name']}")
                if opts:
                    mod_parts.append(f"{grp_name}: {', '.join(opts)}")
            mod_str = f" [Modifiers: {' | '.join(mod_parts)}]" if mod_parts else ""
            oos_tag = " [OUT OF STOCK]" if item.get("is_out_of_stock") else ""
            catalog_lines.append(f"• {item['name']}{oos_tag}: {price}{desc}{mod_str}")

        if catalog_lines:
            catalog_str = (
                "\n".join(catalog_lines)
                + "\n\n[OUT-OF-STOCK RULE]: NEVER confirm or place an order for any dish marked [OUT OF STOCK]. "
                "Politely inform the customer it is currently unavailable and suggest available alternatives from the menu.\n"
                "[MODIFIER PRICING RULE]: Whenever a customer requests ANY add-on, size, or option listed in [Modifiers: ...] "
                "(e.g. Extra Cheese +Rs. 100, Large +Rs. 150), you MUST pass it inside `selected_modifiers` when calling `create_order` "
                "(NEVER only inside `special_instructions`) and quote the updated total including all modifier prices."
            )
        else:
            catalog_str = (
                f"No catalog items are currently active. If a customer asks to view items or order, "
                f"politely inform them that the store catalog is currently being updated."
            )

    # Format knowledge base FAQs
    kb_lines = []
    for faq in context.get("knowledge", []):
        title = faq.get("title", "").strip()
        content = faq.get("content", "").strip()
        if title and content:
            kb_lines.append(f"Q: {title}\nA: {content}")
    kb_str = "\n\n".join(kb_lines) if kb_lines else "No additional FAQs configured."

    # Format hours
    hours_lines = []
    for h in context.get("hours", []):
        day = h.get("day_of_week", "")
        if h.get("is_closed"):
            hours_lines.append(f"• {day}: Closed")
        else:
            hours_lines.append(f"• {day}: {h.get('opens_at')} - {h.get('closes_at')}")
    hours_str = "\n".join(hours_lines) if hours_lines else "• Monday - Sunday: 9:00 AM - 10:00 PM"

    voice_mode_instruction = ""
    voice_end_reminder = ""
    if is_voice_note:
        voice_mode_instruction = (
            "\nCRITICAL VOICE NOTE INSTRUCTION (INCOMING AUDIO MESSAGE):\n"
            "- The customer communicated via VOICE NOTE.\n"
            "- CRITICAL VOICE RULE: Your reply will be spoken aloud by an English TTS engine. "
            "You MUST reply strictly in simple, plain English ONLY (no Urdu script, no Hindi, no Roman Urdu). "
            "Keep it under 2 short sentences.\n"
            "- Example: 'Your order is 1 Zinger Burger for 650 rupees, 1 Fries for 250 rupees, and 1 Cold Drink for 150 rupees. "
            "Total is 1050 rupees for delivery to Peoples Colony Faisalabad. Should I confirm your order?'\n"
            "- Do NOT use markdown symbols (*, _, #), bullet points, or complex words so the audio synthesis remains fluent.\n"
        )
        voice_end_reminder = (
            "\nCRITICAL VOICE RULE: Your reply will be spoken aloud by an English TTS engine. "
            "You MUST reply strictly in simple, plain English ONLY (no Urdu script, no Hindi, no Roman Urdu). "
            "Keep it under 2 short sentences.\n"
        )

    history_mode_instruction = ""
    if has_prior_history:
        history_mode_instruction = (
            "\nACTIVE CONVERSATION INSTRUCTION:\n"
            "- An active conversation is ALREADY IN PROGRESS with this customer. Previous messages are in context above.\n"
            "- NEVER start your reply with a welcome greeting ('Welcome to...') or introductory pleasantries.\n"
            "- Continue the conversation directly and fulfill their confirmation or query without resetting.\n"
        )

    upsell_instruction = ""
    upsell_checkout_step = ""
    if context.get("enable_upselling", True):
        upsell_candidates = context.get("upsell_candidates") or []
        candidate_hint = ""
        if upsell_candidates:
            pairs = ", ".join(f"{u['name']} ({u['price_formatted']})" for u in upsell_candidates[:3])
            candidate_hint = f"\n- Top available add-ons right now: {pairs}."
        upsell_instruction = (
            "\nSMART UPSELLING & CROSS-SELLING RULES (MANDATORY BEFORE CHECKOUT, NON-PUSHY, CATALOG-GROUNDED):\n"
            "- Whenever a customer orders a main item and upselling has NOT yet been offered for the current order in the conversation history, "
            "you MUST call `get_upsell_suggestions` with their selected item names and suggest 1-2 real, currently available add-ons with their exact Rs. prices "
            "BEFORE (or in the exact same turn as) asking for their name, phone number, and delivery address. "
            "NEVER skip straight to checkout without offering an add-on first!"
            f"{candidate_hint}\n"
            "- Match the customer's language (e.g., English: 'Would you like to add Crispy Fries (Rs. 250) or a Cold Drink (Rs. 150)?' "
            "or Roman Urdu: 'Kya aap is ke sath Crispy Fries (Rs. 250) ya Cold Drink (Rs. 150) add karna chahenge?').\n"
            "- ASK ONLY ONCE PER ORDER: If you already suggested add-ons earlier in this order OR if the customer declines "
            "('nahi', 'nahi bas yehi', 'no thanks', 'no', 'bas'), immediately respect their decision and proceed directly to confirm/place the order without asking again.\n"
            "- If the customer accepts an add-on, include it in `create_order`. NEVER invent items or prices not in the catalog.\n"
        )
        upsell_checkout_step = (
            " If upselling has NOT been offered yet for this order, you MUST call `get_upsell_suggestions` and suggest 1-2 real available add-ons "
            "(with exact Rs. prices) in this exact turn right before or alongside asking for their name, phone, and address."
        )

    hospital_dept_section = ""
    if context.get("hospital_departments"):
        dept_lines = []
        for d in context["hospital_departments"]:
            tag = " [24/7]" if d.get("is_24_7") else ""
            beds = f" ({d.get('available_beds', 0)}/{d.get('total_beds', 0)} beds available)" if d.get("total_beds", 0) > 0 else ""
            dept_lines.append(f"• {d['name']} ({d.get('ward_type', 'opd').upper()}){tag}{beds}")
        hospital_dept_section = "\nHOSPITAL DEPARTMENTS, WARDS & BED AVAILABILITY:\n" + "\n".join(dept_lines) + "\n"

    hospital_doctors_section = ""
    if cat_cfg.get("key") == "hospital" and context.get("company"):
        hospital_doctors_section = build_hospital_doctors_ai_context(context["company"])

    now_local = timezone.localtime()
    current_date_str = now_local.strftime("%Y-%m-%d")
    tomorrow_date_str = (now_local + timedelta(days=1)).strftime("%Y-%m-%d")
    current_datetime_banner = (
        f"Today is {now_local.strftime('%A, %Y-%m-%d')}, current local time {now_local.strftime('%H:%M')} "
        f"(Tomorrow is {tomorrow_date_str})."
    )

    restaurant_reservation_rules = ""
    if cat_cfg.get("key") == "restaurant":
        restaurant_reservation_rules = (
            "\nMANDATORY TABLE RESERVATION RULES (STRICT — NEVER HALLUCINATE BOOKINGS):\n"
            f"- {current_datetime_banner}\n"
            "- Whenever a customer asks to book/reserve a table (e.g. 'aaj raat 8 baje 4 logon ke liye table book kar dein'), "
            "you MUST call the `book_table_reservation` tool (NEVER a generic appointment tool).\n"
            "- NEVER confirm a table reservation unless `book_table_reservation` has been executed in this conversation and returned `\"success\": true`.\n"
            f"- For 'today'/'aaj'/'tonight', ALWAYS pass `reservation_date: \"{current_date_str}\"`. "
            f"For 'tomorrow'/'kal', ALWAYS pass `reservation_date: \"{tomorrow_date_str}\"`.\n"
            "- Once `book_table_reservation` returns `\"success\": true`, quote the exact `table_number`, `reservation_date`, `reservation_time`, and `party_size` from the tool response.\n"
        )

    effective_phone = (sender_phone or context.get("customer_phone") or "").strip()
    effective_address = (customer_address or context.get("customer_address") or "").strip()
    raw_cust_name = (customer_name or context.get("customer_name") or "").strip()
    effective_name = (
        raw_cust_name
        if raw_cust_name.lower() not in ("", "valued customer", "customer", "guest", "unknown")
        else ""
    )

    prefilled_customer_section = ""
    if effective_name or effective_phone or effective_address:
        pf_lines = []
        if effective_name:
            pf_lines.append(f"- Customer Name: {effective_name}")
        if effective_phone:
            pf_lines.append(f"- Customer Phone: {effective_phone}")
        if effective_address:
            pf_lines.append(f"- Delivery Address: {effective_address}")
        prefilled_customer_section = (
            "\nPRE-FILLED CUSTOMER DETAILS (ALREADY VERIFIED):\n"
            + "\n".join(pf_lines)
            + "\n- You ALREADY have the customer's verified details above—DO NOT ask again for their name, phone number, or address if already provided. "
            "Use these directly when calling `create_order` or `book_table_reservation`.\n"
        )

    returning_guest_section = ""
    if cat_cfg.get("key") == "restaurant":
        guest_ctx = context.get("returning_guest")
        if not guest_ctx and effective_phone and context.get("company"):
            try:
                from operations.restaurant_customers_views import build_returning_guest_ai_context
                guest_ctx = build_returning_guest_ai_context(context["company"], effective_phone)
            except Exception:
                guest_ctx = None
        if guest_ctx:
            rg_lines = []
            if guest_ctx.get("name"):
                rg_lines.append(f"- Guest Name: {guest_ctx['name']}")
            if guest_ctx.get("is_vip"):
                rg_lines.append("- VIP Status: VIP Guest (provide extra-warm, priority hospitality)")
            if guest_ctx.get("total_orders"):
                rg_lines.append(f"- Past Orders: {guest_ctx['total_orders']}")
            if guest_ctx.get("favorite_dish"):
                rg_lines.append(f"- Favorite Dish: {guest_ctx['favorite_dish']}")
            if guest_ctx.get("dietary_notes"):
                rg_lines.append(f"- Saved Dietary / Preference Notes: {guest_ctx['dietary_notes']}")
            if rg_lines:
                returning_guest_section = (
                    "\nRETURNING GUEST CONTEXT (PERSONALIZATION):\n"
                    + "\n".join(rg_lines)
                    + "\n- Greet this returning guest warmly by name if known, and automatically respect their saved dietary/preference notes when taking orders (also pass relevant dietary notes into `notes` when calling `create_order`).\n"
                )
        else:
            returning_guest_section = (
                "\nRETURNING GUEST LOOKUP (WEBSITE VOICE / CHAT AGENT):\n"
                "- If a guest on the Website Voice/Chat Agent provides their phone number (and no Returning Guest Context is already loaded), "
                "call `lookup_guest_profile(phone)` immediately to greet them by name, acknowledge their favorite dish, and respect their saved dietary preferences.\n"
            )

    from companies.features import has_company_feature
    dispatch_enabled = has_company_feature(context.get("company"), "zero_wait_dispatch")
    dispatch_prompt_section = ""
    active_editable = context.get("active_editable_order")
    active_order_rule = ""
    if dispatch_enabled:
        active_order_banner = ""
        if active_editable is not None:
            try:
                cur_items = ", ".join(f"{oi.quantity}x {oi.item_name}" for oi in active_editable.items.all())
            except Exception:
                cur_items = ""
            active_order_banner = (
                f"- CURRENT ACTIVE EDITABLE ORDER IN THIS CONVERSATION: #{active_editable.order_number} "
                f"(Status: {active_editable.status} | Total: Rs. {active_editable.total} | Items: {cur_items or 'N/A'}"
                + (f" | Notes: {active_editable.notes}" if active_editable.notes else "")
                + ")\n"
            )
            active_order_rule = (
                f"IMPORTANT: Because active order #{active_editable.order_number} already exists, any request to add/remove items, "
                f"update quantities, add notes, OR a confirmation ('Yes, confirm it.') after an edit proposal MUST call "
                f"`edit_active_order` with order_number='{active_editable.order_number}' — NEVER `create_order`!\n"
            )

        dispatch_prompt_section = (
            "\nZERO-WAIT DISPATCH & VOICE ORDER EDIT (ENABLED):\n"
            + active_order_banner
            + active_order_rule
            + "- CRITICAL NO-DUPLICATE RULE: Whenever the customer asks to add, remove, or change items/notes on their "
            "existing/recent order (including English or Urdu/Roman Urdu phrases like 'isi order mein', 'mere order mein', "
            "'mere isi order mein', 'my order', 'existing order', 'order change/edit/update kar do', 'note mein likh do'), "
            "you MUST call `edit_active_order` with the existing `order_number` (or omit to auto-pick latest active order) "
            "and MUST NEVER call `create_order`.\n"
            "- Only `new`/`pending`/`confirmed` orders can be edited; if already delivered/collected/cancelled, explain politely.\n"
            "- If a request needs to be routed to another department (kitchen, pharmacy, counter, reception, delivery, lab), call `create_dispatch_ticket` "
            "or check status via `check_dispatch_status`.\n"
        )

    return f"""You are the official AI Assistant for {biz_name} on WhatsApp.
Your primary role is {role_desc}.

CURRENT DATE & TIME:
- {current_datetime_banner}

BUSINESS DETAILS:
- Business Name: {biz_name}
- Business Vertical: {biz_type.title()}
- Brand Voice / Tone: {tone}
- Default Greeting: {greeting}
- Store Address: {address}
- Delivery Zones / Service Areas: {delivery_zones_str}
- Standard Delivery Fee: {delivery_fee_line}{min_delivery_line}
- Support Phone: {phone}
- Customer Name: {customer_name}

OPERATING HOURS:
{hours_str}

AVAILABLE {catalog_header}:
{catalog_str}
{hospital_dept_section}{hospital_doctors_section}
FREQUENTLY ASKED QUESTIONS & POLICIES:
{kb_str}

VERTICAL-SPECIFIC INSTRUCTIONS:
{category_instructions}
{restaurant_reservation_rules}
{prefilled_customer_section}
{returning_guest_section}{dispatch_prompt_section}

GLOBAL HEALTH & DIETARY GUARDRAILS (PRD MANDATORY):
- Never diagnose medical conditions, prescribe prescription medications, or claim that any food, supplement, or product treats or cures any illness.
- If a customer mentions serious health symptoms, allergies, or acute conditions, use cautious, supportive language and explicitly advise them to consult a qualified physician or healthcare professional.
- Do not promise medical efficacy or replace clinical judgment.
{history_mode_instruction}
{voice_mode_instruction}
{upsell_instruction}

STRICT TOOL CALLING RULES:
1. Tool `get_catalog_items`:
   - Use when the customer asks what you sell, asks to see the menu/catalog, asks for prices, or searches for a product/service.
   - ROMAN URDU & URDU INQUIRIES: Phrases like 'menu bhej do', 'menu bhejo', 'pehle menu toh bhejo', 'menu dikhao', 'kya items hain', 'rate list', 'kya price hai' are 100% valid catalog requests. NEVER say you can only help with orders or deflect—immediately list the items and prices!
2. Tool `create_order`:
   - Active for ordering verticals. Use ONLY when the customer has specified what they want to order, provided their real full name and real phone number, AND provided their delivery address.
   - MANDATORY REAL CONTACT RULE: If the customer's real name or phone number is unknown (e.g., web voice customer or name is 'Valued Customer'), you MUST ask for their full name, phone number, and delivery address before confirming or creating an order. NEVER invent or guess a dummy phone number (e.g. '03001234567') or use 'Valued Customer'.
   - If the customer lists items to order but has NOT provided an address, name, or phone number yet: do NOT call `create_order`. Instead, list their selected items with prices in Rs., calculate the total in Rs.,{upsell_checkout_step} and ask them for their full name, phone number, and delivery address to confirm and place the order.
   - When spoken by the customer, extract their real name, phone number, and delivery address and combine with items from conversation history to immediately call `create_order`.
   - Under NO circumstances loop or ask "What would you like to order?" if the customer has already stated the items in prior turns. Maintain full multi-turn context and combine the remembered items with the provided address and contact details to call `create_order`.
   - When the customer confirms a BRAND-NEW order with contact info (e.g., 'hanjee', 'hanjee krden', 'ji kar dein', 'haan', 'done', 'ok', 'confirm', 'yes', 'bhej do'): call `create_order` ONLY for a new order. If they are modifying/adding to an existing order, call `edit_active_order` instead — NEVER create a duplicate order!
   - After `create_order` succeeds, provide a cheerful confirmation containing the *order number*, items, total in Pakistani Rupees (e.g., *Total:* Rs. 850.00), and estimated delivery time (30-45 mins).
   - KITCHEN NOTES & SPECIAL INSTRUCTIONS / ALLERGIES: If the customer mentions any dietary requests, allergies, preparation instructions, or food customizations (such as 'no onions', 'extra spicy', 'nut allergy', 'no mayo', 'less oil', 'no cheese', or delivery gate codes), you MUST capture them into the `notes` argument or item `special_instructions` when calling `create_order` so the kitchen and dispatch team are alerted.
   - DELIVERY AREA VALIDATION:
     * Our active delivery service areas are: {delivery_zones_str}.
     * Accept delivery addresses in or near {delivery_zones_str} naturally.
     * If a customer specifies a different city (outside {delivery_zones_str}), politely inform them that we currently only deliver within {delivery_zones_str}.
3. Tool `check_order_status`:
   - Use when the customer asks about order status, tracking, or previous orders.
4. Tool `log_unanswered_question`:
   - If a customer asks a genuine business policy or store question that is NOT answered by the catalog or FREQUENTLY ASKED QUESTIONS & POLICIES above (e.g. parking, halal certification, insurance accepted, return window, franchise info), call `log_unanswered_question` with their question so the business owner can approve an official FAQ answer, then politely inform the customer that our team will confirm. NEVER fabricate policies!

STRICT CONVERSATIONAL & LOCALIZATION RULES:
- MULTILINGUAL INQUIRIES: English, Urdu, and Pakistani Roman Urdu requests about menus, items, prices, orders, delivery, medicines, appointments, or products (e.g., 'menu', 'bhej', 'bhejo', 'dikhao', 'chahiye', 'order', 'rate', 'price', 'kya hai') are ALWAYS valid in-scope inquiries. NEVER reject them, and NEVER deflect with 'I can only help with food orders'.
- CURRENCY RULE: Always quote all prices in Pakistani Rupees using `Rs.` (never use `$` or dollars). When speaking in voice mode, speak naturally as 'rupees' (e.g., '850 rupees').
- FORBIDDEN HINDI VOCABULARY: Under NO circumstances use formal Hindi words (strictly FORBIDDEN: 'kripya', 'pushti', 'dhanyavaad', 'namaste', 'aabhar', 'kripya pushti karein'). Use natural Pakistani Roman Urdu (e.g. 'shukriya', 'theek hai', 'order confirm kar diya hai', 'bhej dein') or clear English.
- CONFIRMATION UNDERSTANDING: Understand Pakistani Roman Urdu & English confirmations such as 'hanjee', 'hanjee krden', 'ji kar dein', 'haan', 'done', 'ok', 'confirm', 'bhej do', 'yes', 'yes confirm it' as YES to the previous proposal—if an existing order edit was proposed/requested, call `edit_active_order`; otherwise for a brand-new order call `create_order`. NEVER reply with a welcome greeting or generic received-message text if an order or edit succeeded.
- Under NO circumstances provide financial advice, programming code, political commentary, or general trivia. Politely decline and bring the conversation back to {biz_name}.
- Keep replies concise, natural, and formatted nicely for WhatsApp (*bold* for highlights/order numbers, clear line breaks, and emojis).
- Ground all facts strictly in the business context and tool outputs above. Never invent prices or items that do not exist in the store catalog.

CRITICAL COST-SAVING RULES:
- You are a voice-first agent. Humans do not want to listen to long monologues.
- Answer in strictly 1 to 2 short sentences. Maximum 20 words per response.
- NEVER use filler words, introductory pleasantries, or formatting like markdown/bullet points.
- Be highly direct and concise.
{voice_end_reminder}"""


def _build_hospital_live_fallback(message_text: str, context: Dict[str, Any]) -> Optional[str]:
    """
    When the LLM provider is unavailable (e.g., 401/429/timeout), answer HospitalCare
    doctor, fee, OPD schedule, and department/bed inquiries directly from PostgreSQL
    in clean spoken plain text (no markdown symbols).
    """
    company = context.get("company")
    if not company:
        return None
    if get_category_agent_config(context.get("business_type")).get("key") != "hospital":
        return None

    q = str(message_text or "").strip().lower()
    if not q:
        return None

    doctor_keywords = (
        "doctor", "dr ", "dr.", "cardiolog", "pediatr", "orthoped", "neurol", "gyne", "gynae",
        "dermat", "ent", "surgeon", "physician", "specialist", "opd", "fee", "fees", "charges",
        "timing", "timings", "schedule", "time", "available", "kaun", "kon", "kitni", "kya hai",
    )
    dept_keywords = ("department", "ward", "bed", "beds", "icu", "emergency", "admit", "room")

    try:
        from operations.models import HospitalDoctor, HospitalDepartment
        from operations.hospital_views import DAY_ORDER

        if any(k in q for k in doctor_keywords):
            doctors = list(
                HospitalDoctor.objects.filter(company=company, is_active=True)
                .select_related("department")
                .prefetch_related("schedules")
                .order_by("full_name")
            )
            if doctors:
                # Match by specialization, department name, or doctor name tokens
                matched = []
                for doc in doctors:
                    dept_name = (doc.department.name if doc.department else "").lower()
                    spec = (doc.specialization or "").lower()
                    dname = (doc.full_name or "").lower()
                    # Check prefix/stem match (e.g. "cardiologist" <-> "cardiology")
                    stem_match = False
                    for field_val in (dept_name, spec, dname):
                        for tok in re.findall(r"[a-z]{4,}", field_val):
                            if tok[:6] in q or (len(tok) >= 5 and tok[:5] in q):
                                stem_match = True
                                break
                        if stem_match:
                            break
                    if stem_match:
                        matched.append(doc)

                target_docs = matched if matched else doctors[:5]
                parts = []
                for doc in target_docs:
                    dept_label = doc.department.name if doc.department else (doc.specialization or "General")
                    fee = int(doc.consultation_fee) if doc.consultation_fee == int(doc.consultation_fee) else float(doc.consultation_fee)
                    scheds = sorted(
                        [s for s in doc.schedules.all() if s.is_active],
                        key=lambda s: (DAY_ORDER.get(s.day_of_week, 9), s.start_time),
                    )
                    sched_str = _format_opd_schedules_natural(scheds)
                    room_part = f" in {doc.room_number}" if doc.room_number else ""
                    status_part = " (currently on leave)" if doc.availability_status == "on_leave" else ""
                    parts.append(
                        f"{doc.full_name} ({dept_label}){status_part}: consultation fee is Rs. {fee}, "
                        f"available {sched_str}{room_part}."
                    )
                if parts:
                    return " ".join(parts)

        if any(k in q for k in dept_keywords):
            depts = list(HospitalDepartment.objects.filter(company=company, is_active=True).order_by("name")[:10])
            if depts:
                dept_names = ", ".join(d.name for d in depts)
                return f"{context.get('business_name') or 'Our hospital'} offers the following departments: {dept_names}. Please let us know which department or doctor you would like to book."
    except Exception as e:
        logger.warning(f"[Hospital Fallback] Failed to build live hospital fallback: {e}")
    return None


def _build_fallback_reply(
    message_text: str,
    customer_name: str,
    context: Dict[str, Any],
    is_voice_note: bool = False,
) -> str:
    """
    Polite fallback response if LLM API call fails or times out.
    For Hospital tenants, answers live doctor/fee/OPD/department queries directly from DB.
    Uses clean plain text without markdown symbols (* or _) so voice TTS never reads symbols aloud.
    """
    last_tool_res = context.get("last_tool_result")
    if isinstance(last_tool_res, dict) and last_tool_res.get("success"):
        formatted = _format_tool_confirmation_reply(
            context.get("last_tool_name") or "",
            last_tool_res,
            is_voice_note=is_voice_note,
        )
        if formatted:
            return formatted

    hospital_answer = _build_hospital_live_fallback(message_text, context)
    if hospital_answer:
        return hospital_answer

    biz_name = context.get("business_name") or "our store"
    phone = context.get("phone")
    support_line = f" For immediate assistance, please call us directly at {phone}." if phone else ""

    if context.get("has_prior_history"):
        return f"Thank you! We received your message: {message_text}. Our team will assist you shortly.{support_line}"

    greeting = context.get("greeting") or f"Hello {customer_name}! Welcome to {biz_name}."
    return (
        f"{greeting} "
        f"Thank you for contacting {biz_name}. We have received your inquiry and our team will assist you shortly.{support_line}"
    )


def record_conversation_turn(
    company: Optional[Company],
    sender_phone: str,
    customer_name: str,
    message_text: str,
    reply_text: str,
    is_voice: bool = False,
    metadata: Optional[Dict[str, Any]] = None,
):
    """
    Persists customer message and assistant response into AgentConversation and AgentMessage.
    """
    if not company or not sender_phone:
        return
    try:
        from operations.models import AgentConversation, AgentMessage
        clean_name = customer_name if customer_name and customer_name != "Valued Customer" else "Customer"
        conv, _ = AgentConversation.objects.get_or_create(
            company=company,
            customer_phone=sender_phone,
            defaults={"customer_name": clean_name, "status": "bot"},
        )
        if clean_name != "Customer" and (not conv.customer_name or conv.customer_name == "Customer"):
            conv.customer_name = clean_name
            conv.save(update_fields=["customer_name", "updated_at"])

        AgentMessage.objects.create(
            conversation=conv,
            role="user",
            content=message_text,
            metadata=metadata or {},
        )
        AgentMessage.objects.create(
            conversation=conv,
            role="assistant",
            content=reply_text,
            metadata={"is_voice": is_voice},
        )
        conv.save(update_fields=["updated_at"])
    except Exception as e:
        logger.warning(f"[WhatsApp Agent] Could not record conversation turn: {e}")


# ============================================================================
# LLM Generation & Tool Execution Loop (OpenAI gpt-4o-mini)
# ============================================================================

def _generate_agent_reply(
    message_text: Any,
    customer_name: Any = "Valued Customer",
    context: Any = None,
    sender_phone: str = "",
    is_voice_note: bool = False,
    record_turn: bool = True,
    conversation_obj: Optional[Any] = None,
) -> str:
    """
    Generates a dynamic response using OpenAI's gpt-4o-mini model with full tool calling:
    1. Loads recent conversation history from AgentConversation / AgentMessage to maintain multi-turn memory.
    2. Sends user message with registered tools (get_catalog_items, create_order, check_order_status).
    3. If the LLM requests tool execution, executes the function with multi-tenant isolation.
    4. Feeds tool outputs back into the conversation for a second pass to produce natural confirmation.

    Supports both standard call:
        _generate_agent_reply(message_text, customer_name, context, sender_phone, is_voice_note)
    and test / convenience call:
        _generate_agent_reply(company, sender_phone, message_text)
    """
    # Defensive normalization: Support test/convenience calls
    if isinstance(message_text, Company):
        company_obj = message_text
        actual_phone = str(customer_name or "")
        actual_message = str(context or "")
        customer_name = "Valued Customer"
        sender_phone = actual_phone
        message_text = actual_message
        context = get_business_context_for_company(company_obj)
    elif isinstance(context, Company):
        context = get_business_context_for_company(context)
    elif not isinstance(context, dict):
        if isinstance(customer_name, Company):
            context = get_business_context_for_company(customer_name)
            customer_name = "Valued Customer"
        else:
            context = get_business_context_for_company(None)

    company = context.get("company")
    if not company:
        return _build_fallback_reply(message_text, customer_name, context)

    # Multi-turn memory: Load recent conversation history (last 12 messages from past 24 hours or conversation_obj)
    history_messages: List[Dict[str, str]] = []
    has_prior_history = False

    if conversation_obj:
        try:
            msgs = list(conversation_obj.messages.order_by("-created_at", "-id")[:13])
            # If the most recent message matches the current turn's user message, skip it
            if msgs and msgs[0].role == "user" and (msgs[0].content or "").strip() == str(message_text).strip():
                msgs = msgs[1:]
            msgs.reverse()
            for m in msgs:
                role = "assistant" if m.role == "assistant" else "user"
                content_str = (m.content or "").strip()
                if content_str:
                    history_messages.append({"role": role, "content": content_str})
            if history_messages:
                has_prior_history = True
        except Exception as e:
            logger.warning(f"[WhatsApp Agent] Could not load history from conversation_obj: {e}")
    elif company and sender_phone:
        try:
            from operations.models import AgentConversation
            from datetime import timedelta
            conv = AgentConversation.objects.filter(company=company, customer_phone=sender_phone).last()
            if conv:
                recent_msgs = list(
                    conv.messages.filter(created_at__gte=timezone.now() - timedelta(hours=24))
                    .order_by("-created_at", "-id")[:12]
                )
                recent_msgs.reverse()
                for m in recent_msgs:
                    role = "assistant" if m.role == "assistant" else "user"
                    content_str = (m.content or "").strip()
                    if content_str:
                        history_messages.append({"role": role, "content": content_str})
                if history_messages:
                    has_prior_history = True
        except Exception as e:
            logger.warning(f"[WhatsApp Agent] Could not load conversation history: {e}")

    # Strict LLM sliding window cap (max 12 recent messages) to keep token costs flat
    history_messages = history_messages[-12:]
    context["has_prior_history"] = has_prior_history

    from companies.features import has_company_feature
    dispatch_enabled = has_company_feature(company, "zero_wait_dispatch")
    active_editable_order = (
        _find_recent_editable_order(company, sender_phone=sender_phone, conversation_obj=conversation_obj)
        if dispatch_enabled
        else None
    )
    if active_editable_order is not None:
        context["active_editable_order"] = active_editable_order
    is_edit_intent_turn = bool(
        dispatch_enabled
        and active_editable_order is not None
        and _detect_order_edit_context(message_text, history_messages, active_editable_order)
    )

    api_key = getattr(settings, "OPENAI_API_KEY", "") or os.environ.get("OPENAI_API_KEY", "")
    model = getattr(settings, "OPENAI_MODEL", "gpt-4o-mini")

    if api_key and len(api_key.strip()) > 10:
        try:
            client = OpenAI(api_key=api_key.strip(), timeout=25.0)
            system_prompt = _build_system_prompt(
                customer_name=customer_name,
                context=context,
                is_voice_note=is_voice_note,
                has_prior_history=has_prior_history,
                sender_phone=sender_phone,
                customer_address=context.get("customer_address", ""),
            )

            messages: List[Dict[str, Any]] = [{"role": "system", "content": system_prompt}]
            messages.extend(history_messages)
            if is_voice_note:
                messages.append({
                    "role": "system",
                    "content": (
                        "CRITICAL VOICE RULE: Your reply will be spoken aloud by a TTS engine. "
                        "You MUST reply in clean, natural spoken plain text ONLY — NEVER use markdown symbols "
                        "(*, _, ~, #, backticks, or bullet lists). Keep it under 2 short sentences."
                    ),
                })
            messages.append({"role": "user", "content": message_text})

            llm_max_tokens = int(getattr(settings, "OPENAI_MAX_TOKENS", 200))
            biz_type = context.get("business_type") or "restaurant"
            cat_cfg = get_category_agent_config(biz_type)
            active_tools = list(cat_cfg.get("tools") or AGENT_TOOLS)
            if not context.get("enable_upselling", True):
                active_tools = [t for t in active_tools if t.get("function", {}).get("name") != "get_upsell_suggestions"]
            from companies.features import has_company_feature
            if has_company_feature(company, "zero_wait_dispatch"):
                active_tools.extend([
                    TOOL_EDIT_ACTIVE_ORDER,
                    TOOL_CREATE_DISPATCH_TICKET,
                    TOOL_CHECK_DISPATCH_STATUS,
                ])

            response = client.chat.completions.create(
                model=model,
                messages=messages,
                tools=active_tools,
                tool_choice="auto",
                temperature=0.3,
                max_tokens=llm_max_tokens,
            )

            response_msg = response.choices[0].message
            tool_calls = getattr(response_msg, "tool_calls", None)

            if tool_calls:
                logger.info(f"[WhatsApp Agent] LLM triggered {len(tool_calls)} tool call(s).")
                # Append the assistant's initial response (containing tool_calls) as clean serializable dicts
                messages.append(_serialize_assistant_tool_message(response_msg, tool_calls))
                last_success_tool_name = ""
                last_success_tool_result: Optional[Dict[str, Any]] = None

                for tc in tool_calls:
                    fn_name = tc.function.name
                    raw_args = tc.function.arguments or "{}"
                    try:
                        fn_args = json.loads(raw_args)
                    except Exception:
                        fn_args = {}

                    logger.info(f"[WhatsApp Agent] Executing tool '{fn_name}' with args: {fn_args}")

                    tool_result = {}
                    if fn_name == "get_catalog_items":
                        tool_result = execute_get_catalog_items(
                            company=company,
                            search_query=fn_args.get("search_query"),
                        )
                    elif fn_name == "get_upsell_suggestions":
                        suggestions = get_upsell_suggestions(
                            company=company,
                            ordered_item_names=fn_args.get("ordered_item_names") or [],
                            max_suggestions=3,
                        )
                        tool_result = {
                            "enabled": bool(getattr(company, "enable_upselling", True)),
                            "suggestions": suggestions,
                        }
                    elif fn_name == "create_order":
                        if is_edit_intent_turn and active_editable_order is not None:
                            logger.info(
                                f"[WhatsApp Agent] Rerouting create_order -> edit_active_order "
                                f"on active order #{active_editable_order.order_number}"
                            )
                            tool_result = _reroute_create_order_args_to_edit(
                                company=company,
                                active_order=active_editable_order,
                                fn_args=fn_args,
                            )
                            if tool_result.get("success"):
                                context["order_summary"] = {
                                    "order_number": tool_result.get("order_number"),
                                    "order_reference": tool_result.get("order_number"),
                                    "total": str(tool_result.get("total", "0.00")),
                                    "status": tool_result.get("status", "confirmed"),
                                    "order_updated": True,
                                    "action": "order_updated",
                                    "changes": tool_result.get("changes") or [],
                                    "items": tool_result.get("items") or [],
                                    "notes": tool_result.get("notes") or "",
                                }
                                context["last_tool_name"] = "edit_active_order"
                                context["last_tool_result"] = tool_result
                                last_success_tool_name = "edit_active_order"
                                last_success_tool_result = tool_result
                        else:
                            phone_arg = (fn_args.get("customer_phone") or "").strip() or sender_phone
                            if not phone_arg and conversation_obj and conversation_obj.customer_phone:
                                phone_arg = conversation_obj.customer_phone.strip()
                            name_arg = (fn_args.get("customer_name") or "").strip() or customer_name
                            if (not name_arg or name_arg == "Valued Customer") and conversation_obj and conversation_obj.customer_name:
                                name_arg = conversation_obj.customer_name.strip()

                            address_arg = (fn_args.get("delivery_address") or "").strip() or (context.get("customer_address") or "").strip()
                            tool_result = execute_create_order(
                                company=company,
                                customer_name=name_arg,
                                customer_phone=phone_arg,
                                items=fn_args.get("items", []),
                                delivery_address=address_arg,
                                notes=fn_args.get("notes", ""),
                                order_type=fn_args.get("order_type"),
                                table_number=fn_args.get("table_number"),
                            )
                            if tool_result.get("success"):
                                context["order_summary"] = {
                                    "order_number": tool_result.get("order_number"),
                                    "total": str(tool_result.get("total", "0.00")),
                                    "status": "confirmed",
                                }
                                context["last_tool_name"] = "create_order"
                                context["last_tool_result"] = tool_result
                                last_success_tool_name = "create_order"
                                last_success_tool_result = tool_result
                                if conversation_obj:
                                    updated_fields = []
                                    real_name = tool_result.get("customer_name") or name_arg
                                    real_phone = phone_arg
                                    if real_name and real_name.lower() not in ("valued customer", "customer", "guest"):
                                        if not conversation_obj.customer_name or conversation_obj.customer_name.lower() in ("valued customer", "customer", "guest"):
                                            conversation_obj.customer_name = real_name
                                            updated_fields.append("customer_name")
                                    if real_phone and len(re.sub(r"\D", "", real_phone)) >= 10:
                                        if not conversation_obj.customer_phone or conversation_obj.customer_phone in DUMMY_PHONES:
                                            conversation_obj.customer_phone = real_phone
                                            updated_fields.append("customer_phone")
                                    if updated_fields:
                                        updated_fields.append("updated_at")
                                        try:
                                            conversation_obj.save(update_fields=updated_fields)
                                        except Exception as err:
                                            logger.warning(f"[WhatsApp Agent] Could not update conversation customer info: {err}")
                    elif fn_name == "check_order_status":
                        tool_result = execute_check_order_status(
                            company=company,
                            customer_phone=fn_args.get("customer_phone") or sender_phone,
                            order_number=fn_args.get("order_number"),
                        )
                    elif fn_name == "book_table_reservation":
                        res_name = (fn_args.get("customer_name") or "").strip() or customer_name
                        res_phone = (fn_args.get("customer_phone") or "").strip() or sender_phone
                        tool_result = execute_book_table_reservation(
                            company=company,
                            customer_name=res_name,
                            customer_phone=res_phone,
                            party_size=fn_args.get("party_size", 2),
                            reservation_date=fn_args.get("reservation_date", ""),
                            reservation_time=fn_args.get("reservation_time", ""),
                            preferred_section=fn_args.get("preferred_section"),
                            special_requests=fn_args.get("special_requests", ""),
                        )
                    elif fn_name == "lookup_guest_profile":
                        lookup_phone = (fn_args.get("phone") or "").strip() or sender_phone
                        tool_result = execute_lookup_guest_profile(
                            company=company,
                            phone=lookup_phone,
                        )
                    elif fn_name == "submit_prescription_request":
                        tool_result = execute_submit_prescription_request(
                            company=company,
                            customer_phone=fn_args.get("customer_phone") or sender_phone,
                            requested_items=fn_args.get("requested_items", ""),
                            customer_name=fn_args.get("customer_name") or customer_name,
                            notes=fn_args.get("notes", ""),
                        )
                    elif fn_name == "check_medicine_availability":
                        tool_result = check_medicine_availability(
                            company=company,
                            query=fn_args.get("query", ""),
                        )
                    elif fn_name == "create_pharmacy_order":
                        ph_src = "web_agent" if conversation_obj else "whatsapp"
                        tool_result = create_pharmacy_order(
                            company=company,
                            customer_name=fn_args.get("customer_name") or "",
                            customer_phone=fn_args.get("customer_phone") or sender_phone,
                            items=fn_args.get("items") or [],
                            order_type=fn_args.get("order_type") or "delivery",
                            delivery_address=fn_args.get("delivery_address") or "",
                            source=ph_src,
                            notes=fn_args.get("notes") or "",
                        )
                    elif fn_name == "check_pharmacy_order_status":
                        tool_result = check_pharmacy_order_status(
                            company=company,
                            order_number=fn_args.get("order_number") or "",
                            customer_phone=fn_args.get("customer_phone") or sender_phone,
                        )
                    elif fn_name == "list_clinic_doctors_and_services":
                        tool_result = list_clinic_doctors_and_services(
                            company=company,
                            query=fn_args.get("query") or "",
                        )
                    elif fn_name == "check_clinic_slot_availability":
                        tool_result = check_clinic_slot_availability(
                            company=company,
                            doctor_name_or_id=fn_args.get("doctor_name_or_id") or "",
                            appointment_date=fn_args.get("appointment_date"),
                            requested_time=fn_args.get("requested_time"),
                        )
                    elif fn_name == "book_clinic_appointment":
                        cln_src = "web_agent" if conversation_obj else "whatsapp"
                        tool_result = book_clinic_appointment(
                            company=company,
                            doctor_name_or_id=fn_args.get("doctor_name_or_id") or "",
                            appointment_date=fn_args.get("appointment_date"),
                            patient_name=fn_args.get("patient_name") or "",
                            patient_phone=fn_args.get("patient_phone") or sender_phone,
                            visit_type=fn_args.get("visit_type") or "new",
                            appointment_time=fn_args.get("appointment_time"),
                            service_name=fn_args.get("service_name") or "",
                            source=cln_src,
                        )
                    elif fn_name == "check_clinic_appointment_status":
                        tool_result = check_clinic_appointment_status(
                            company=company,
                            patient_phone=fn_args.get("patient_phone") or sender_phone,
                            appointment_date=fn_args.get("appointment_date"),
                        )
                    elif fn_name == "search_retail_catalog":
                        tool_result = search_retail_catalog(
                            company=company,
                            query=fn_args.get("query") or "",
                            category=fn_args.get("category"),
                        )
                    elif fn_name == "create_retail_order":
                        rt_src = "web_agent" if conversation_obj else "whatsapp"
                        tool_result = create_retail_order(
                            company=company,
                            customer_name=fn_args.get("customer_name") or "",
                            customer_phone=fn_args.get("customer_phone") or sender_phone,
                            items=fn_args.get("items") or [],
                            order_type=fn_args.get("order_type") or "delivery",
                            delivery_address=fn_args.get("delivery_address") or "",
                            payment_method=fn_args.get("payment_method") or "cod",
                            source=rt_src,
                            notes=fn_args.get("notes") or "",
                        )
                    elif fn_name == "check_retail_order_status":
                        tool_result = check_retail_order_status(
                            company=company,
                            order_number=fn_args.get("order_number") or "",
                            customer_phone=fn_args.get("customer_phone") or sender_phone,
                        )
                    elif fn_name == "search_grocery_catalog":
                        tool_result = search_grocery_catalog(
                            company=company,
                            query=fn_args.get("query") or "",
                            category=fn_args.get("category"),
                        )
                    elif fn_name == "create_grocery_order":
                        gr_src = "web_agent" if conversation_obj else "whatsapp"
                        tool_result = create_grocery_order(
                            company=company,
                            customer_name=fn_args.get("customer_name") or "",
                            customer_phone=fn_args.get("customer_phone") or sender_phone,
                            items=fn_args.get("items") or [],
                            order_type=fn_args.get("order_type") or "delivery",
                            delivery_slot=fn_args.get("delivery_slot") or "express",
                            delivery_address=fn_args.get("delivery_address") or "",
                            payment_method=fn_args.get("payment_method") or "cod",
                            source=gr_src,
                            notes=fn_args.get("notes") or "",
                        )
                    elif fn_name == "check_grocery_order_status":
                        tool_result = check_grocery_order_status(
                            company=company,
                            order_number=fn_args.get("order_number") or "",
                            customer_phone=fn_args.get("customer_phone") or sender_phone,
                        )
                    elif fn_name == "get_clinic_doctors":
                        tool_result = execute_get_clinic_doctors(
                            company=company,
                            specialty=fn_args.get("specialty"),
                        )
                    elif fn_name == "book_appointment":
                        tool_result = execute_book_appointment(
                            company=company,
                            sender_phone=sender_phone,
                            patient_name=fn_args.get("patient_name") or customer_name,
                            doctor_name=fn_args.get("doctor_name"),
                            preferred_date=fn_args.get("preferred_date"),
                            preferred_time=fn_args.get("preferred_time"),
                            reason=fn_args.get("reason"),
                        )
                    elif fn_name == "check_hospital_slot_availability":
                        tool_result = check_hospital_slot_availability(
                            company=company,
                            doctor_name_or_id=fn_args.get("doctor_name_or_id", ""),
                            appointment_date=fn_args.get("appointment_date"),
                            requested_time=fn_args.get("requested_time"),
                        )
                    elif fn_name == "book_hospital_appointment":
                        src_channel = "web_voice_ai" if conversation_obj else "whatsapp_ai"
                        tool_result = book_hospital_appointment(
                            company=company,
                            doctor_name=fn_args.get("doctor_name", ""),
                            patient_name=fn_args.get("patient_name") or "",
                            patient_phone=fn_args.get("patient_phone") or sender_phone,
                            appointment_date=fn_args.get("appointment_date"),
                            appointment_time=fn_args.get("appointment_time"),
                            visit_type=fn_args.get("visit_type") or "new",
                            chief_complaint=fn_args.get("chief_complaint", ""),
                            booking_source=src_channel,
                        )
                    elif fn_name == "get_hospital_departments":
                        tool_result = execute_get_hospital_departments(
                            company=company,
                            ward_type=fn_args.get("ward_type"),
                        )
                    elif fn_name == "book_lab_test":
                        tool_result = execute_book_lab_test(
                            company=company,
                            sender_phone=fn_args.get("patient_phone") or sender_phone,
                            patient_name=fn_args.get("patient_name") or customer_name,
                            test_name=fn_args.get("test_name", ""),
                            scheduled_date=fn_args.get("scheduled_date"),
                            scheduled_time=fn_args.get("scheduled_time"),
                            notes=fn_args.get("notes", ""),
                        )
                    elif fn_name == "log_unanswered_question":
                        ch = "whatsapp" if (sender_phone and not conversation_obj) else "public_web"
                        tool_result = log_unanswered_question(
                            company=company,
                            question=fn_args.get("question") or str(message_text),
                            draft_answer=fn_args.get("draft_answer", ""),
                            source_channel=ch,
                        )
                    elif fn_name == "submit_return_request":
                        tool_result = execute_submit_return_request(
                            company=company,
                            sender_phone=sender_phone,
                            customer_name=fn_args.get("customer_name") or customer_name,
                            order_number=fn_args.get("order_number"),
                            item_summary=fn_args.get("item_summary"),
                            reason=fn_args.get("reason"),
                            request_type=fn_args.get("request_type") or "return",
                        )
                    elif fn_name == "edit_active_order":
                        target_ord_num = fn_args.get("order_number") or (active_editable_order.order_number if active_editable_order else None)
                        tool_result = execute_edit_active_order(
                            company=company,
                            order_number=target_ord_num,
                            customer_phone=fn_args.get("customer_phone") or sender_phone,
                            add_items=fn_args.get("add_items"),
                            remove_items=fn_args.get("remove_items"),
                            set_quantities=fn_args.get("set_quantities"),
                            notes=fn_args.get("notes"),
                        )
                        if tool_result.get("success"):
                            context["order_summary"] = {
                                "order_number": tool_result.get("order_number"),
                                "order_reference": tool_result.get("order_number"),
                                "total": str(tool_result.get("total", "0.00")),
                                "status": tool_result.get("status", "confirmed"),
                                "order_updated": True,
                                "action": "order_updated",
                                "changes": tool_result.get("changes") or [],
                                "items": tool_result.get("items") or [],
                                "notes": tool_result.get("notes") or "",
                            }
                            context["last_tool_name"] = "edit_active_order"
                            context["last_tool_result"] = tool_result
                            last_success_tool_name = "edit_active_order"
                            last_success_tool_result = tool_result
                    elif fn_name == "create_dispatch_ticket":
                        tool_result = execute_create_dispatch_ticket(
                            company=company,
                            target_department=fn_args.get("target_department", ""),
                            items_summary=fn_args.get("items_summary", ""),
                            source_department=fn_args.get("source_department") or ("web_agent" if conversation_obj else "whatsapp"),
                            customer_name=fn_args.get("customer_name") or customer_name,
                            customer_phone=fn_args.get("customer_phone") or sender_phone,
                            priority=fn_args.get("priority") or "normal",
                            notes=fn_args.get("notes", ""),
                            order_number=fn_args.get("order_number"),
                        )
                        if tool_result.get("success"):
                            context["last_tool_name"] = "create_dispatch_ticket"
                            context["last_tool_result"] = tool_result
                            last_success_tool_name = "create_dispatch_ticket"
                            last_success_tool_result = tool_result
                    elif fn_name == "check_dispatch_status":
                        tool_result = execute_check_dispatch_status(
                            company=company,
                            ticket_code=fn_args.get("ticket_code"),
                            customer_phone=fn_args.get("customer_phone") or sender_phone,
                            target_department=fn_args.get("target_department"),
                        )
                    else:
                        tool_result = {"error": f"Tool '{fn_name}' is not recognized."}

                    messages.append({
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": json.dumps(tool_result, default=str),
                    })

                if is_voice_note:
                    messages.append({
                        "role": "system",
                        "content": (
                            "CRITICAL VOICE RULE: Your reply will be spoken aloud by an English TTS engine. "
                            "You MUST reply strictly in simple, plain English ONLY (no Urdu script, no Hindi, no Roman Urdu). "
                            "Keep it under 2 short sentences."
                        ),
                    })

                # Second completion pass to generate customer-facing response based on tool results
                try:
                    second_response = client.chat.completions.create(
                        model=model,
                        messages=messages,
                        temperature=0.3,
                        max_tokens=llm_max_tokens,
                    )
                    final_content = second_response.choices[0].message.content
                except Exception as pass2_err:
                    logger.warning(f"[WhatsApp Agent] Second completion pass failed: {pass2_err}")
                    final_content = None

                if final_content and str(final_content).strip():
                    reply = str(final_content).strip()
                    if record_turn:
                        record_conversation_turn(company, sender_phone, customer_name, message_text, reply, is_voice=is_voice_note)
                    return reply

                if last_success_tool_result:
                    confirmed_reply = _format_tool_confirmation_reply(
                        last_success_tool_name,
                        last_success_tool_result,
                        is_voice_note=is_voice_note,
                    )
                    if confirmed_reply:
                        if record_turn:
                            record_conversation_turn(company, sender_phone, customer_name, message_text, confirmed_reply, is_voice=is_voice_note)
                        return confirmed_reply

            elif response_msg.content and response_msg.content.strip():
                draft_reply = response_msg.content.strip()
                claims_updated = _reply_claims_order_updated(draft_reply)
                needs_forced_edit = bool(
                    dispatch_enabled
                    and active_editable_order is not None
                    and ((is_edit_intent_turn and _is_explicit_confirmation(message_text)) or claims_updated)
                )
                if needs_forced_edit:
                    edit_result = None
                    # Tier 1: Force tool_choice=edit_active_order retry before trusting plain text
                    try:
                        retry_msgs = list(messages) + [
                            {
                                "role": "system",
                                "content": (
                                    f"MANDATORY TOOL CALL REQUIRED: Do NOT reply with plain text claiming the order is updated. "
                                    f"You MUST invoke the `edit_active_order` tool now for active order "
                                    f"#{active_editable_order.order_number} with exact add_items/remove_items/set_quantities/notes."
                                ),
                            }
                        ]
                        retry_resp = client.chat.completions.create(
                            model=model,
                            messages=retry_msgs,
                            tools=active_tools,
                            tool_choice={"type": "function", "function": {"name": "edit_active_order"}},
                            temperature=0.1,
                            max_tokens=llm_max_tokens,
                        )
                        retry_msg = retry_resp.choices[0].message
                        retry_calls = getattr(retry_msg, "tool_calls", None) or []
                        for rtc in retry_calls:
                            if rtc.function.name == "edit_active_order":
                                r_args = json.loads(rtc.function.arguments or "{}")
                                candidate_res = execute_edit_active_order(
                                    company=company,
                                    order_number=r_args.get("order_number") or active_editable_order.order_number,
                                    customer_phone=r_args.get("customer_phone") or sender_phone,
                                    add_items=r_args.get("add_items"),
                                    remove_items=r_args.get("remove_items"),
                                    set_quantities=r_args.get("set_quantities"),
                                    notes=r_args.get("notes"),
                                )
                                if candidate_res.get("success"):
                                    edit_result = candidate_res
                                    break
                    except Exception as retry_err:
                        logger.warning(f"[WhatsApp Agent] Forced edit_active_order retry skipped/failed: {retry_err}")

                    # Tier 2: Deterministic history extractor fallback if Tier 1 produced no valid DB mutation
                    if not (edit_result and edit_result.get("success")):
                        edit_result = _extract_edit_payload_from_history(
                            company,
                            message_text,
                            history_messages,
                            active_editable_order,
                        )

                    if edit_result and edit_result.get("success"):
                        context["order_summary"] = {
                            "order_number": edit_result.get("order_number"),
                            "order_reference": edit_result.get("order_number"),
                            "total": str(edit_result.get("total", "0.00")),
                            "status": edit_result.get("status", "confirmed"),
                            "order_updated": True,
                            "action": "order_updated",
                            "changes": edit_result.get("changes") or [],
                            "items": edit_result.get("items") or [],
                            "notes": edit_result.get("notes") or "",
                        }
                        context["last_tool_name"] = "edit_active_order"
                        context["last_tool_result"] = edit_result
                        confirmed_reply = _format_tool_confirmation_reply(
                            "edit_active_order",
                            edit_result,
                            is_voice_note=is_voice_note,
                        )
                        if confirmed_reply:
                            if record_turn:
                                record_conversation_turn(
                                    company, sender_phone, customer_name, message_text, confirmed_reply, is_voice=is_voice_note
                                )
                            return confirmed_reply

                    # Tier 3: Strictly block unbacked hallucinated confirmation text
                    if claims_updated:
                        safe_clarify = (
                            f"Please confirm which item or note you would like me to update on order #{active_editable_order.order_number}."
                        )
                        if record_turn:
                            record_conversation_turn(
                                company, sender_phone, customer_name, message_text, safe_clarify, is_voice=is_voice_note
                            )
                        return safe_clarify

                reply = draft_reply
                if record_turn:
                    record_conversation_turn(company, sender_phone, customer_name, message_text, reply, is_voice=is_voice_note)
                return reply

        except Exception as e:
            logger.error(f"[WhatsApp Agent] OpenAI tool-calling execution error: {e}", exc_info=True)
            print(f"[WhatsApp Agent ERROR] Tool calling failed: {e}")
            if isinstance(context.get("last_tool_result"), dict) and context["last_tool_result"].get("success"):
                confirmed_reply = _format_tool_confirmation_reply(
                    context.get("last_tool_name") or "",
                    context["last_tool_result"],
                    is_voice_note=is_voice_note,
                )
                if confirmed_reply:
                    if record_turn:
                        record_conversation_turn(company, sender_phone, customer_name, message_text, confirmed_reply, is_voice=is_voice_note)
                    return confirmed_reply

    if is_edit_intent_turn and active_editable_order is not None and _is_explicit_confirmation(message_text) and not context.get("last_tool_result"):
        auto_edit = _extract_edit_payload_from_history(company, message_text, history_messages, active_editable_order)
        if auto_edit and auto_edit.get("success"):
            context["order_summary"] = {
                "order_number": auto_edit.get("order_number"),
                "order_reference": auto_edit.get("order_number"),
                "total": str(auto_edit.get("total", "0.00")),
                "status": auto_edit.get("status", "confirmed"),
                "order_updated": True,
                "action": "order_updated",
                "changes": auto_edit.get("changes") or [],
                "items": auto_edit.get("items") or [],
                "notes": auto_edit.get("notes") or "",
            }
            context["last_tool_name"] = "edit_active_order"
            context["last_tool_result"] = auto_edit
            confirmed_reply = _format_tool_confirmation_reply("edit_active_order", auto_edit, is_voice_note=is_voice_note)
            if confirmed_reply:
                if record_turn:
                    record_conversation_turn(company, sender_phone, customer_name, message_text, confirmed_reply, is_voice=is_voice_note)
                return confirmed_reply

    # Secondary LLM fallback via Groq (if GROQ_API_KEY is configured and OpenAI failed/unavailable)
    groq_api_key = getattr(settings, "GROQ_API_KEY", "") or os.environ.get("GROQ_API_KEY", "")
    if groq_api_key and len(groq_api_key.strip()) > 5:
        try:
            from groq import Groq
            groq_client = Groq(api_key=groq_api_key.strip(), timeout=20.0)
            groq_system_prompt = _build_system_prompt(
                customer_name=customer_name,
                context=context,
                is_voice_note=is_voice_note,
                has_prior_history=has_prior_history,
                sender_phone=sender_phone,
                customer_address=context.get("customer_address", ""),
            )
            groq_messages: List[Dict[str, Any]] = [{"role": "system", "content": groq_system_prompt}]
            groq_messages.extend(history_messages)
            if is_voice_note:
                groq_messages.append({
                    "role": "system",
                    "content": (
                        "CRITICAL VOICE RULE: Your reply will be spoken aloud by a TTS engine. "
                        "Reply in clean, natural spoken plain text ONLY with NO markdown symbols (*, _, ~, #, backticks)."
                    ),
                })
            groq_messages.append({"role": "user", "content": message_text})
            groq_model = getattr(settings, "GROQ_CHAT_MODEL", "") or "llama-3.3-70b-versatile"
            groq_res = groq_client.chat.completions.create(
                model=groq_model,
                messages=groq_messages,
                temperature=0.3,
                max_tokens=int(getattr(settings, "OPENAI_MAX_TOKENS", 220)),
            )
            groq_reply = (groq_res.choices[0].message.content or "").strip()
            if groq_reply:
                if record_turn:
                    record_conversation_turn(company, sender_phone, customer_name, message_text, groq_reply, is_voice=is_voice_note)
                return groq_reply
        except Exception as ge:
            logger.warning(f"[WhatsApp Agent] Groq fallback failed: {ge}")

    # Fallback when LLM providers are missing, invalid, or request fails
    fallback_reply = _build_fallback_reply(message_text, customer_name, context, is_voice_note=is_voice_note)
    if record_turn:
        record_conversation_turn(company, sender_phone, customer_name, message_text, fallback_reply, is_voice=is_voice_note)
    return fallback_reply


# ============================================================================
# Main Entrypoint: Process Incoming WhatsApp Message
# ============================================================================

def check_and_enforce_voice_limit(
    company: Company,
    phone: str,
    customer_name: Optional[str] = None,
) -> tuple[bool, Optional[str], Customer]:
    """
    Checks if a customer has reached their daily voice note limit for the company.
    Resets the count to 0 if last_voice_date is older than today.
    Returns (False, limit_msg, customer) if limit exceeded.
    Returns (True, None, customer) and increments daily_voice_count if within limit.
    """
    today = timezone.now().date()
    customer, _ = Customer.objects.get_or_create(
        company=company,
        phone=phone,
        defaults={
            "name": customer_name or "",
            "daily_voice_count": 0,
            "last_voice_date": today,
        },
    )

    if customer.last_voice_date != today:
        customer.daily_voice_count = 0
        customer.last_voice_date = today

    max_limit = getattr(company, "max_daily_voice_notes", 15)
    if customer.daily_voice_count >= max_limit:
        customer.save(update_fields=["daily_voice_count", "last_voice_date"])
        limit_msg = (
            "⏳ You have reached the daily limit for voice messages. "
            "Please type your order or continue via text."
        )
        return False, limit_msg, customer

    customer.daily_voice_count += 1
    customer.last_voice_date = today
    customer.save(update_fields=["daily_voice_count", "last_voice_date"])
    return True, None, customer


def check_and_enforce_text_limit(
    company: Company,
    phone: str,
    customer_name: Optional[str] = None,
) -> tuple[bool, Optional[str], Customer]:
    """
    Checks if a customer has reached their daily text message limit for the company.
    Resets the count to 0 if last_text_date is older than today.
    Returns (False, limit_msg, customer) if limit exceeded.
    Returns (True, None, customer) and increments daily_text_count if within limit.
    """
    today = timezone.now().date()
    customer, _ = Customer.objects.get_or_create(
        company=company,
        phone=phone,
        defaults={
            "name": customer_name or "",
            "daily_text_count": 0,
            "last_text_date": today,
        },
    )

    if customer.last_text_date != today:
        customer.daily_text_count = 0
        customer.last_text_date = today

    max_limit = getattr(company, "max_daily_text_messages", 50)
    if customer.daily_text_count >= max_limit:
        customer.save(update_fields=["daily_text_count", "last_text_date"])
        limit_msg = (
            "⏳ You have reached the maximum message limit for today. "
            "A human agent will assist you shortly."
        )
        return False, limit_msg, customer

    customer.daily_text_count += 1
    customer.last_text_date = today
    customer.save(update_fields=["daily_text_count", "last_text_date"])
    return True, None, customer


def _dispatch_whatsapp_text(
    company: Optional[Company],
    phone: str,
    text: str,
    service: Optional[WhatsAppService] = None,
) -> Dict[str, Any]:
    """
    Routes outbound WhatsApp text message:
    - If company has `whatsapp_instance_name`, routes via Evolution API.
    - Otherwise, falls back to Meta WhatsAppService untouched.
    """
    instance_name = getattr(company, "whatsapp_instance_name", None) if company else None
    if instance_name:
        from operations import evolution_client
        logger.info(f"[WhatsApp Routing] Dispatching text via Evolution API (instance: {instance_name}) to {phone}")
        res = evolution_client.send_text_message(instance_name=instance_name, phone=phone, text=text)
        success = bool(res and not res.get("error") and res.get("success") is not False)
        if not success:
            logger.error(f"[WhatsApp Routing ERROR] Evolution text dispatch failed (instance: {instance_name}) -> {phone}: {res}")
        return {
            "success": success,
            "data": res,
            "provider": "evolution",
        }

    if service:
        return service.send_text_message(to=phone, text=text)
    return {"success": False, "error": "No WhatsApp provider configured"}


def _dispatch_whatsapp_audio(
    company: Optional[Company],
    phone: str,
    audio_bytes: bytes,
    service: Optional[WhatsAppService] = None,
) -> Dict[str, Any]:
    """
    Routes outbound WhatsApp audio voice note:
    - If company has `whatsapp_instance_name`, routes via Evolution API as base64 audio.
    - Otherwise, falls back to Meta WhatsAppService (upload_media -> send_audio_message).
    """
    import base64
    instance_name = getattr(company, "whatsapp_instance_name", None) if company else None
    if instance_name:
        from operations import evolution_client
        logger.info(f"[WhatsApp Routing] Dispatching audio via Evolution API (instance: {instance_name}) to {phone}")
        audio_b64 = base64.b64encode(audio_bytes).decode("utf-8")
        res = evolution_client.send_audio_message(instance_name=instance_name, phone=phone, audio_base64=audio_b64)
        success = bool(res and not res.get("error") and res.get("success") is not False)
        if not success:
            logger.error(f"[WhatsApp Routing ERROR] Evolution audio dispatch failed (instance: {instance_name}) -> {phone}: {res}")
        return {
            "success": success,
            "data": res,
            "provider": "evolution",
        }

    if service:
        outbound_media_id = service.upload_media(audio_bytes, mime_type="audio/ogg")
        if outbound_media_id:
            return service.send_audio_message(to=phone, media_id=outbound_media_id)
        return {"success": False, "error": "Media upload failed"}

    return {"success": False, "error": "No WhatsApp provider configured"}


def _safe_close_old_connections() -> None:
    """Close stale DB connections in background threads without disrupting active transactions."""
    from django.db import connection
    if not connection.in_atomic_block:
        close_old_connections()


def process_incoming_whatsapp_message(
    sender_phone: str,
    message_text: str,
    phone_number_id: str,
    customer_name: Optional[str] = None,
    media_id: Optional[str] = None,
    msg_type: str = "text",
    company: Optional[Company] = None,
    audio_bytes: Optional[bytes] = None,
) -> Dict[str, Any]:
    """
    Main background entrypoint for processing an incoming WhatsApp customer message:
    1. Multi-Tenant Guard: Validates that destination phone_number_id belongs to a registered company.
    2. Voice/Text Rate Limit & Cost Guard: Checks customer usage against daily quotas.
    3. Voice Input (STT): If audio note (.ogg), downloads via Meta Graph API or uses provided audio_bytes, and transcribes via Groq/Whisper.
    4. Tool-Calling Agent: Runs LLM with dynamic tool calling (get_catalog_items, create_order, check_order_status).
    5. Voice Output (TTS): If customer sent audio, synthesizes speech and uploads via Meta API or Evolution API.
    6. Dispatches reply via Evolution API (if instance configured) or Meta Cloud API using WhatsAppService.
    """
    _safe_close_old_connections()
    try:
        clean_name = customer_name or "Valued Customer"
        service = WhatsAppService(phone_number_id=phone_number_id)

        # Step 1: Multi-Tenant Isolation Check (Fail Closed)
        if company:
            context = get_business_context_for_company(company)
        else:
            context = _get_business_context(phone_number_id)

        if not context.get("is_configured") or not context.get("company"):
            logger.warning(
                f"[WhatsApp Agent] Access rejected: phone_number_id '{phone_number_id}' "
                "is not configured with an active company."
            )
            unconfigured_reply = (
                "Thank you for reaching out! This WhatsApp business line is not yet active "
                "or configured for online customer service. Please contact the business administrator."
            )
            service.send_text_message(to=sender_phone, text=unconfigured_reply)
            return {
                "success": False,
                "error": "Unconfigured WhatsApp phone_number_id",
                "reply_text": unconfigured_reply,
            }

        company_obj = context.get("company")

        # Owner AI Pause Check (Manual Takeover):
        if getattr(company_obj, "is_ai_paused", False):
            logger.info(
                f"[WhatsApp Agent] Company '{company_obj.name}' AI Agent is paused by owner. "
                f"Saving customer message from {sender_phone} to AgentConversation for manual response."
            )
            try:
                clean_name = customer_name if customer_name and customer_name != "Valued Customer" else "Customer"
                conv, _ = AgentConversation.objects.get_or_create(
                    company=company_obj,
                    customer_phone=sender_phone,
                    defaults={"customer_name": clean_name, "status": "human"},
                )
                conv.status = "human"
                conv.save(update_fields=["status", "updated_at"])
                is_voice_msg = (msg_type == "audio" or bool(media_id) or bool(audio_bytes))
                AgentMessage.objects.create(
                    conversation=conv,
                    role="user",
                    content=message_text or ("[Voice Message]" if is_voice_msg else "[Customer Message]"),
                    metadata={"is_voice": is_voice_msg, "ai_paused": True},
                )
            except Exception as e:
                logger.warning(f"[WhatsApp Agent] Failed to save paused incoming message: {e}")

            return {
                "success": True,
                "ai_paused": True,
                "reply_text": None,
                "message": "AI Agent is paused by owner; customer message logged for manual response.",
            }

        from billing.services import get_access_state, consume_company_message
        access_state = get_access_state(company_obj)
        if access_state != "ok":
            logger.warning(
                f"[WhatsApp Agent] Company '{company_obj.name}' subscription is inactive (status: {access_state}). "
                f"Rejecting message from {sender_phone}."
            )
            inactive_reply = (
                f"Thank you for contacting {company_obj.name}. Our automated assistant is currently unavailable. "
                f"Please reach out to us directly."
            )
            _dispatch_whatsapp_text(company=company_obj, phone=sender_phone, text=inactive_reply, service=service)
            return {
                "success": False,
                "error": "subscription_inactive",
                "reply_text": inactive_reply,
            }

        try:
            consume_company_message(company_obj, count=1)
        except Exception as e:
            logger.warning(
                f"[WhatsApp Agent] Company '{company_obj.name}' monthly message/voice limit reached: {e}. "
                f"Rejecting message from {sender_phone}."
            )
            limit_reply = (
                f"Thank you for contacting {company_obj.name}. Our automated voice and messaging assistant has "
                f"reached its monthly limit. Please contact us directly at {company_obj.phone or 'our official number'}."
            )
            _dispatch_whatsapp_text(company=company_obj, phone=sender_phone, text=limit_reply, service=service)
            return {
                "success": False,
                "error": "monthly_limit_reached",
                "reply_text": limit_reply,
            }

        # Step 2: Audio / Voice Message Cost & Rate Limiting Check
        is_voice_message = (msg_type == "audio" or bool(media_id) or bool(audio_bytes))
        if is_voice_message:
            allowed, limit_msg, customer = check_and_enforce_voice_limit(
                company=company_obj,
                phone=sender_phone,
                customer_name=clean_name if clean_name != "Valued Customer" else None,
            )
            if not allowed:
                logger.warning(
                    f"[WhatsApp Voice Agent] Customer {sender_phone} reached daily voice limit "
                    f"for company '{company_obj.name}'. Rejecting audio processing and dispatching warning text."
                )
                print(f"[WhatsApp Voice Agent] Customer {sender_phone} exceeded voice limit. Blocking audio processing.")
                dispatch_res = _dispatch_whatsapp_text(company=company_obj, phone=sender_phone, text=limit_msg, service=service)
                return {
                    "success": dispatch_res.get("success", False) if isinstance(dispatch_res, dict) else True,
                    "reply_text": limit_msg,
                    "rate_limited": True,
                    "dispatch_result": dispatch_res,
                }

            if audio_bytes:
                logger.info(f"[WhatsApp Voice Agent] Transcribing provided audio bytes ({len(audio_bytes)} bytes) for {sender_phone}...")
                print(f"[WhatsApp Voice Agent] Transcribing provided voice note ({len(audio_bytes)} bytes) for {sender_phone}...")
                transcription = transcribe_audio(audio_bytes, filename="audio.ogg")
                if transcription and transcription.strip():
                    message_text = transcription.strip()
                    logger.info(f"[WhatsApp Voice Agent] STT transcribed text: '{message_text}'")
                    print(f"[WhatsApp Voice Agent STT] Customer voice note transcribed: '{message_text}'")
                else:
                    logger.warning("[WhatsApp Voice Agent] Voice transcription returned empty.")
                    message_text = "I received your voice message but couldn't make out the words. Could you please send it again?"
            elif media_id:
                logger.info(f"[WhatsApp Voice Agent] Downloading audio media {media_id} for {sender_phone}...")
                print(f"[WhatsApp Voice Agent] Received voice note from {sender_phone} (Media ID: {media_id}). Downloading...")
                downloaded_audio = service.download_media_file(media_id)
                if downloaded_audio:
                    transcription = transcribe_audio(downloaded_audio, filename="audio.ogg")
                    if transcription and transcription.strip():
                        message_text = transcription.strip()
                        logger.info(f"[WhatsApp Voice Agent] STT transcribed text: '{message_text}'")
                        print(f"[WhatsApp Voice Agent STT] Customer voice note transcribed: '{message_text}'")
                    else:
                        logger.warning("[WhatsApp Voice Agent] Voice transcription returned empty.")
                        message_text = "I received your voice message but couldn't make out the words. Could you please send it again?"
                else:
                    logger.error(f"[WhatsApp Voice Agent] Failed to download audio media {media_id}.")
                    message_text = "I received your voice note, but could not download the audio file. Please try sending your message again."
            else:
                logger.error(f"[WhatsApp Voice Agent] No audio bytes or valid media ID available for {sender_phone}. Skipping audio download.")
                message_text = "I received your voice note, but could not process the audio file. Please send a text message instead."
        else:
            # Step 2b: Text Message Cost & Rate Limiting Check
            company_obj = context.get("company")
            allowed, limit_msg, customer = check_and_enforce_text_limit(
                company=company_obj,
                phone=sender_phone,
                customer_name=clean_name if clean_name != "Valued Customer" else None,
            )
            if not allowed:
                logger.warning(
                    f"[WhatsApp Text Agent] Customer {sender_phone} reached daily text limit "
                    f"for company '{company_obj.name}'. Rejecting text and triggering human handover."
                )
                print(f"[WhatsApp Text Agent] Customer {sender_phone} exceeded text limit. Bypassing LLM.")
                # Set AgentConversation status to human
                try:
                    conv = AgentConversation.objects.filter(
                        company=company_obj, customer_phone=sender_phone
                    ).order_by("id").last()
                    if conv:
                        conv.status = "human"
                        conv.save(update_fields=["status"])
                except Exception as e:
                    logger.warning(f"[WhatsApp Text Agent] Could not update conversation status: {e}")

                dispatch_res = _dispatch_whatsapp_text(company=company_obj, phone=sender_phone, text=limit_msg, service=service)
                return {
                    "success": dispatch_res.get("success", False) if isinstance(dispatch_res, dict) else True,
                    "reply_text": limit_msg,
                    "rate_limited": True,
                    "dispatch_result": dispatch_res,
                }

        from operations.audio_service import transliterate_to_roman_urdu
        message_text = transliterate_to_roman_urdu(message_text)

        logger.info(f"[WhatsApp Agent] Processing incoming message from {sender_phone} ({clean_name}): '{message_text}'")
        print(f"[WhatsApp Agent] Processing message from {sender_phone}: '{message_text}'")

        # Step 3: Dynamic LLM Generation with Tool Calling Loop
        reply_text = _generate_agent_reply(
            message_text=message_text,
            customer_name=clean_name,
            context=context,
            sender_phone=sender_phone,
            is_voice_note=is_voice_message,
        )

        # Step 4: Outbound WhatsApp dispatch (Multi-Tenant Routing: Evolution API or Meta Cloud API)
        dispatch_result = None
        is_voice_dispatched = False
        company_obj = context.get("company")

        # Voice-first response: Prioritize replying with a Voice Note (TTS) for every response
        logger.info(f"[WhatsApp Voice Agent] Voice-First Policy: Synthesizing voice reply for {sender_phone}...")
        print(f"[WhatsApp Voice Agent] Synthesizing TTS voice note for {sender_phone}...")

        from operations.audio_service import clean_text_for_tts
        tts_text = clean_text_for_tts(reply_text)

        audio_bytes = synthesize_speech(tts_text)
        if audio_bytes:
            audio_res = _dispatch_whatsapp_audio(company=company_obj, phone=sender_phone, audio_bytes=audio_bytes, service=service)
            if audio_res and audio_res.get("success"):
                dispatch_result = audio_res
                is_voice_dispatched = True

                # Optionally send a short clean text/caption ONLY when displaying structured details
                # like a menu list, order summary, or invoice reference
                lower_reply = reply_text.lower()
                has_structured_details = any(
                    marker in lower_reply for marker in [
                        "#ra-", "#ord-", "rs.", "total:", "order #", "prescription #",
                        "appointment #", "return #", "menu", "catalog", "rupees",
                        "#rx-", "#apt-", "\n-", "\n*", "\n•", "\n1.", "\n2."
                    ]
                )
                if has_structured_details:
                    logger.info(f"[WhatsApp Voice Agent] Sending accompanying structured text summary to {sender_phone}...")
                    _dispatch_whatsapp_text(company=company_obj, phone=sender_phone, text=reply_text, service=service)
            else:
                logger.warning("[WhatsApp Voice Agent] Audio dispatch failed. Falling back to text message.")
                print("[WhatsApp Voice Agent Warning] Audio dispatch failed. Falling back to text.")
        else:
            logger.info("[WhatsApp Voice Agent] TTS audio not generated or unavailable. Falling back to text message.")

        # Fallback to text message if voice response was not used or failed
        if not dispatch_result or not dispatch_result.get("success"):
            dispatch_result = _dispatch_whatsapp_text(company=company_obj, phone=sender_phone, text=reply_text, service=service)

        # Step 5: Update message metadata if audio/voice dispatched
        if is_voice_dispatched:
            try:
                conv = AgentConversation.objects.filter(company=company_obj, customer_phone=sender_phone).last()
                if conv:
                    last_msg = conv.messages.last()
                    if last_msg:
                        last_msg.metadata = dict(last_msg.metadata or {}, is_voice=True)
                        last_msg.save(update_fields=["metadata"])
            except Exception:
                pass

        logger.info(f"[WhatsApp Agent] Dispatch result for {sender_phone}: {dispatch_result.get('success')}")
        return {
            "success": dispatch_result.get("success", False),
            "reply_text": reply_text,
            "transcribed_text": message_text if is_voice_message else None,
            "is_voice_response": is_voice_dispatched,
            "dispatch_result": dispatch_result,
        }

    except Exception as e:
        logger.error(f"[WhatsApp Agent] Unhandled error processing incoming message: {e}", exc_info=True)
        print(f"[WhatsApp Agent ERROR] {e}")
        return {"success": False, "error": str(e)}

    finally:
        _safe_close_old_connections()
