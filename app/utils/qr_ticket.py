"""
Shared Pickup Ticket & Canonical QR Identity utilities for IRON 1.

When a rider confirms pickup, every order receives:
- bag_tag: Human-readable ticket/bag tag (e.g. "BAG-10482")
- qr_code: Canonical scannable QR identity ("IRON1|BAG:BAG-10482|ORD:IRN-10482")
- picked_up_count: Verified garment count collected at doorstep
- picked_up_at: ISO-8601 UTC timestamp of ticket generation
- pickup_notes: Optional rider notes at pickup

To guarantee zero breakage across deployments where the SQL migration may not yet
have been applied, ticket metadata is stored both in top-level columns (when present)
and mirrored inside `address_snapshot.pickup_ticket`.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple


POST_PICKUP_STATUSES = {
    "PICKED_UP",
    "STEAM_IRONING",
    "QUALITY_CHECK",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
}


def normalize_bag_tag(
    bag_tag: Optional[str],
    order_number: Optional[str] = None,
    order_id: Optional[str] = None,
) -> str:
    raw = (bag_tag or "").strip().upper()
    if raw:
        cleaned = re.sub(r"[^A-Z0-9\-_]", "", raw)
        if cleaned:
            return cleaned
    ord_num = (order_number or "").strip().upper()
    if ord_num:
        suffix = ord_num.replace("IRN-", "").strip("-")
        if suffix:
            return f"BAG-{suffix}"
    oid = re.sub(r"[^A-Z0-9]", "", (order_id or "").upper())
    return f"BAG-{oid[:6] or '000001'}"


def build_qr_code(bag_tag: str, order_number: Optional[str] = None, order_id: Optional[str] = None) -> str:
    tag = normalize_bag_tag(bag_tag, order_number, order_id)
    ord_ref = (order_number or "").strip().upper() or (order_id or "").strip().upper() or tag
    return f"IRON1|BAG:{tag}|ORD:{ord_ref}"


def parse_qr_lookup(raw_code: str) -> Dict[str, Optional[str]]:
    """
    Parses any scanned QR payload or manually entered lookup identifier:
    - Canonical QR string: "IRON1|BAG:BAG-10482|ORD:IRN-10482"
    - JSON payload: {"qr_code": "...", "bag_tag": "...", "order_number": "..."}
    - Bag tag: "BAG-10482"
    - Order number: "IRN-10482"
    - Order UUID
    """
    raw = (raw_code or "").strip()
    if not raw:
        return {"raw": "", "qr_code": None, "bag_tag": None, "order_number": None, "order_id": None}

    qr_code: Optional[str] = None
    bag_tag: Optional[str] = None
    order_number: Optional[str] = None
    order_id: Optional[str] = None

    # JSON format support
    if raw.startswith("{") and raw.endswith("}"):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                qr_code = (parsed.get("qr_code") or "").strip() or None
                bag_tag = (parsed.get("bag_tag") or "").strip().upper() or None
                order_number = (parsed.get("order_number") or "").strip().upper() or None
                order_id = (parsed.get("order_id") or parsed.get("id") or "").strip() or None
        except Exception:
            pass

    # Canonical pipe-delimited format: IRON1|BAG:...|ORD:...
    if "IRON1|" in raw.upper() and "|" in raw:
        qr_code = raw.upper() if raw.upper().startswith("IRON1|") else raw
        for part in raw.split("|"):
            upper_part = part.strip().upper()
            if upper_part.startswith("BAG:"):
                bag_tag = part.split(":", 1)[1].strip().upper()
            elif upper_part.startswith("ORD:"):
                order_number = part.split(":", 1)[1].strip().upper()
            elif upper_part.startswith("ID:"):
                order_id = part.split(":", 1)[1].strip()

    upper_raw = raw.upper()
    if not bag_tag and upper_raw.startswith("BAG-"):
        bag_tag = upper_raw
    if not order_number and upper_raw.startswith("IRN-"):
        order_number = upper_raw
    if not order_id and re.fullmatch(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}", raw):
        order_id = raw

    if not qr_code and bag_tag and order_number:
        qr_code = build_qr_code(bag_tag, order_number, order_id)

    return {
        "raw": raw,
        "qr_code": qr_code,
        "bag_tag": bag_tag,
        "order_number": order_number,
        "order_id": order_id,
    }


def extract_ticket_from_order(order: Dict[str, Any]) -> Dict[str, Any]:
    """Extracts ticket fields from dedicated columns or address_snapshot.pickup_ticket."""
    snapshot = order.get("address_snapshot")
    ticket_snap = snapshot.get("pickup_ticket") if isinstance(snapshot, dict) else None
    if not isinstance(ticket_snap, dict):
        ticket_snap = {}

    order_number = (order.get("order_number") or "").strip()
    order_id = (order.get("id") or "").strip()
    status = (order.get("status") or "").strip().upper()

    bag_tag = (order.get("bag_tag") or ticket_snap.get("bag_tag") or "").strip() or None
    qr_code = (order.get("qr_code") or ticket_snap.get("qr_code") or "").strip() or None
    picked_up_count = order.get("picked_up_count")
    if picked_up_count is None:
        picked_up_count = ticket_snap.get("picked_up_count")
    picked_up_at = order.get("picked_up_at") or ticket_snap.get("picked_up_at")
    pickup_notes = order.get("pickup_notes") or ticket_snap.get("pickup_notes")

    # Ensure every post-pickup order always exposes a deterministic QR identity
    if status in POST_PICKUP_STATUSES:
        if not bag_tag:
            bag_tag = normalize_bag_tag(None, order_number, order_id)
        if not qr_code:
            qr_code = build_qr_code(bag_tag, order_number, order_id)
    elif bag_tag and not qr_code:
        qr_code = build_qr_code(bag_tag, order_number, order_id)

    return {
        "bag_tag": bag_tag,
        "qr_code": qr_code,
        "picked_up_count": int(picked_up_count) if picked_up_count is not None else None,
        "picked_up_at": picked_up_at,
        "pickup_notes": pickup_notes,
    }


def enrich_order_ticket(order: Dict[str, Any]) -> Dict[str, Any]:
    """Returns a shallow copy of order with unified ticket/QR fields populated."""
    if not isinstance(order, dict):
        return order
    enriched = dict(order)
    ticket = extract_ticket_from_order(enriched)
    enriched["bag_tag"] = ticket["bag_tag"]
    enriched["qr_code"] = ticket["qr_code"]
    enriched["picked_up_count"] = ticket["picked_up_count"]
    enriched["picked_up_at"] = ticket["picked_up_at"]
    enriched["pickup_notes"] = ticket["pickup_notes"]
    return enriched


def enrich_orders_list(orders: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [enrich_order_ticket(o) for o in (orders or [])]


def build_pickup_ticket_payload(
    order: Dict[str, Any],
    bag_tag: Optional[str] = None,
    item_count: Optional[int] = None,
    driver_notes: Optional[str] = None,
    driver_name: Optional[str] = None,
    driver_phone: Optional[str] = None,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """
    Creates the canonical pickup ticket dict and merged address_snapshot dict
    when a pickup rider collects an order.
    """
    order_number = (order.get("order_number") or "").strip()
    order_id = (order.get("id") or "").strip()

    existing_items = order.get("items") or order.get("order_items") or []
    computed_count = sum(int(i.get("quantity") or 1) for i in existing_items) if existing_items else 3
    final_count = int(item_count) if item_count and int(item_count) > 0 else computed_count

    final_bag_tag = normalize_bag_tag(bag_tag, order_number, order_id)
    final_qr_code = build_qr_code(final_bag_tag, order_number, order_id)
    now_iso = datetime.now(timezone.utc).isoformat()

    ticket = {
        "bag_tag": final_bag_tag,
        "qr_code": final_qr_code,
        "order_id": order_id,
        "order_number": order_number,
        "picked_up_count": final_count,
        "picked_up_at": now_iso,
        "pickup_notes": (driver_notes or "").strip() or None,
        "picked_up_by": (driver_name or order.get("driver_name") or "").strip() or None,
        "picked_up_by_phone": (driver_phone or order.get("driver_phone") or "").strip() or None,
    }

    existing_snapshot = order.get("address_snapshot")
    merged_snapshot = dict(existing_snapshot) if isinstance(existing_snapshot, dict) else {}
    merged_snapshot["pickup_ticket"] = ticket

    return ticket, merged_snapshot


def order_matches_lookup(order: Dict[str, Any], lookup: Dict[str, Optional[str]]) -> bool:
    enriched = enrich_order_ticket(order)
    raw_lower = (lookup.get("raw") or "").strip().lower()
    if not raw_lower:
        return False

    candidates = [
        (enriched.get("qr_code") or "").strip().lower(),
        (enriched.get("bag_tag") or "").strip().lower(),
        (enriched.get("order_number") or "").strip().lower(),
        (enriched.get("id") or "").strip().lower(),
    ]
    if raw_lower in candidates:
        return True

    for key in ("qr_code", "bag_tag", "order_number", "order_id"):
        val = (lookup.get(key) or "").strip().lower()
        if val and val in candidates:
            return True

    return False


def persist_pickup_ticket(
    supabase_client: Any,
    order: Dict[str, Any],
    base_updates: Dict[str, Any],
    ticket: Dict[str, Any],
    merged_snapshot: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Persists pickup confirmation + QR ticket to Supabase.
    Attempts dedicated columns first and cleanly falls back to storing
    the ticket inside address_snapshot if the SQL migration hasn't been applied yet.
    """
    order_id = order["id"]
    full_update = {
        **base_updates,
        "bag_tag": ticket["bag_tag"],
        "qr_code": ticket["qr_code"],
        "picked_up_count": ticket["picked_up_count"],
        "picked_up_at": ticket["picked_up_at"],
        "pickup_notes": ticket.get("pickup_notes"),
        "address_snapshot": merged_snapshot,
    }

    updated_row = None
    try:
        res = supabase_client.table("orders").update(full_update).eq("id", order_id).execute()
        if res.data:
            updated_row = res.data[0]
    except Exception as exc:
        print(f"[QR TICKET UPDATE NOTICE] Falling back to address_snapshot ticket persistence: {exc}")
        fallback_update = {
            **base_updates,
            "address_snapshot": merged_snapshot,
        }
        res = supabase_client.table("orders").update(fallback_update).eq("id", order_id).execute()
        if res.data:
            updated_row = res.data[0]

    # Record rich ticket audit entry in order_timeline (non-fatal)
    try:
        timeline_entry = {
            "order_id": order_id,
            "status": base_updates.get("status", "PICKED_UP"),
            "title": f"Pickup Ticket Generated ({ticket['bag_tag']})",
            "description": (
                f"QR Identity {ticket['qr_code']} • {ticket['picked_up_count']} garments verified"
                + (f" • Note: {ticket['pickup_notes']}" if ticket.get("pickup_notes") else "")
            ),
            "changed_by": ticket.get("picked_up_by") or "RIDER",
        }
        supabase_client.table("order_timeline").insert(timeline_entry).execute()
    except Exception as tl_exc:
        print(f"[TIMELINE INSERT NOTICE] {tl_exc}")

    # Re-fetch full order with items
    try:
        full_res = (
            supabase_client.table("orders")
            .select("*, items:order_items(*)")
            .eq("id", order_id)
            .single()
            .execute()
        )
        if full_res.data:
            return enrich_order_ticket(full_res.data)
    except Exception:
        pass

    merged = {**order, **(updated_row or base_updates), "address_snapshot": merged_snapshot}
    merged["bag_tag"] = ticket["bag_tag"]
    merged["qr_code"] = ticket["qr_code"]
    merged["picked_up_count"] = ticket["picked_up_count"]
    merged["picked_up_at"] = ticket["picked_up_at"]
    merged["pickup_notes"] = ticket.get("pickup_notes")
    return enrich_order_ticket(merged)


def trace_order_in_supabase(supabase_client: Any, code: str) -> Optional[Dict[str, Any]]:
    """
    Traces an order/bag by scanned QR code, bag tag, order number, or UUID.
    Works with both dedicated columns and address_snapshot fallback.
    """
    lookup = parse_qr_lookup(code)
    if not lookup["raw"]:
        return None

    matched_order = None

    # 1. Fast direct indexed queries when dedicated columns or order identifiers match
    direct_checks: List[Tuple[str, str]] = []
    if lookup["qr_code"]:
        direct_checks.append(("qr_code", lookup["qr_code"]))
    if lookup["bag_tag"]:
        direct_checks.append(("bag_tag", lookup["bag_tag"]))
    if lookup["order_number"]:
        direct_checks.append(("order_number", lookup["order_number"]))
    if lookup["order_id"]:
        direct_checks.append(("id", lookup["order_id"]))
    raw_val = lookup["raw"]
    direct_checks.append(("qr_code", raw_val))
    direct_checks.append(("bag_tag", raw_val.upper()))
    direct_checks.append(("order_number", raw_val.upper()))

    seen_checks = set()
    for col, val in direct_checks:
        if not val or (col, val) in seen_checks:
            continue
        seen_checks.add((col, val))
        try:
            res = (
                supabase_client.table("orders")
                .select("*, items:order_items(*)")
                .eq(col, val)
                .limit(1)
                .execute()
            )
            if res.data:
                matched_order = res.data[0]
                break
        except Exception as exc:
            print(f"[QR TRACE DIRECT NOTICE] ({col}): {exc}")

    # 2. Fallback scan across recent orders (covers address_snapshot.pickup_ticket before migration)
    if matched_order is None:
        res = (
            supabase_client.table("orders")
            .select("*, items:order_items(*)")
            .order("created_at", desc=True)
            .limit(200)
            .execute()
        )
        for candidate in (res.data or []):
            if order_matches_lookup(candidate, lookup):
                matched_order = candidate
                break

    if matched_order is None:
        return None

    enriched = enrich_order_ticket(matched_order)
    timeline: List[Dict[str, Any]] = []
    try:
        tl_res = (
            supabase_client.table("order_timeline")
            .select("*")
            .eq("order_id", enriched["id"])
            .order("created_at", desc=False)
            .execute()
        )
        timeline = tl_res.data or []
    except Exception:
        pass

    return {
        "order": enriched,
        "timeline": timeline,
        "ticket": {
            "bag_tag": enriched.get("bag_tag"),
            "qr_code": enriched.get("qr_code"),
            "order_id": enriched.get("id"),
            "order_number": enriched.get("order_number"),
            "picked_up_count": enriched.get("picked_up_count"),
            "picked_up_at": enriched.get("picked_up_at"),
            "pickup_notes": enriched.get("pickup_notes"),
        },
    }
