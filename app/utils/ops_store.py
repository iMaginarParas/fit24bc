import copy
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


def phone_last10(phone: Optional[str]) -> str:
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) > 10:
        return digits[-10:]
    return digits


def format_indian_phone(phone: Optional[str]) -> str:
    raw = (phone or "").strip()
    digits = phone_last10(raw)
    if len(digits) == 10:
        return f"+91 {digits}"
    return raw


def _is_missing_table_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return (
        "pgrst205" in msg
        or "42p01" in msg
        or "does not exist" in msg
        or "could not find the table" in msg
    )


def _fallback_store_of(supabase_client: Any):
    store = getattr(supabase_client, "fallback_store", None)
    if store is not None:
        return store
    from app.database import _fallback_store
    return _fallback_store


def exec_with_table_fallback(supabase_client: Any, table_name: str, query_fn):
    """
    Runs a query against `supabase_client.table(table_name)`.
    If the live Supabase database does not yet have `table_name` migrated,
    automatically runs the same query against the resilient local FallbackStore.
    """
    try:
        return query_fn(supabase_client.table(table_name))
    except Exception as exc:
        if _is_missing_table_error(exc):
            fb = _fallback_store_of(supabase_client)
            return query_fn(fb.table(table_name))
        raise


def upsert_driver_directory(
    supabase_client: Any,
    *,
    name: str,
    phone: str,
    vehicle: Optional[str] = None,
    zone: Optional[str] = None,
    franchise_id: Optional[str] = None,
    status: str = "ONLINE",
) -> Optional[Dict[str, Any]]:
    digits = phone_last10(phone)
    clean_phone = format_indian_phone(phone)
    if not clean_phone:
        return None
    clean_name = (name or "Delivery Partner").strip()
    driver_id = f"drv-{digits}" if digits else f"drv-{uuid.uuid4().hex[:8]}"
    now_iso = datetime.now(timezone.utc).isoformat()

    record: Dict[str, Any] = {
        "id": driver_id,
        "name": clean_name,
        "phone": clean_phone,
        "vehicle": (vehicle or "Motorcycle").strip(),
        "zone": (zone or "Metro Operations").strip(),
        "status": status or "ONLINE",
        "rating": 4.9,
        "is_active": True,
        "updated_at": now_iso,
    }
    if franchise_id:
        record["franchise_id"] = franchise_id

    # Always mirror into fallback store too for instantaneous local consistency
    try:
        fb = _fallback_store_of(supabase_client)
        existing_fb = fb.table("drivers").select("*").eq("id", driver_id).execute()
        if existing_fb.data:
            fb.table("drivers").update(record).eq("id", driver_id).execute()
        else:
            record_ins = {**record, "created_at": now_iso}
            fb.table("drivers").insert(record_ins).execute()
    except Exception:
        pass

    try:
        res = supabase_client.table("drivers").select("*").eq("id", driver_id).execute()
        if res.data:
            upd = supabase_client.table("drivers").update(record).eq("id", driver_id).execute()
            return upd.data[0] if upd.data else res.data[0]
        ins_rec = {**record, "created_at": now_iso}
        ins = supabase_client.table("drivers").insert(ins_rec).execute()
        return ins.data[0] if ins.data else ins_rec
    except Exception as exc:
        if _is_missing_table_error(exc):
            return record
        print(f"[DRIVER DIRECTORY NOTICE] {exc}")
        return record


def get_merged_drivers(supabase_client: Any, all_orders: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    drivers_by_key: Dict[str, Dict[str, Any]] = {}

    def _key_for(phone: str, name: str) -> str:
        d = phone_last10(phone)
        return d if d else name.lower().strip()

    # 1. Start with persisted drivers directory (Supabase or FallbackStore)
    try:
        res = exec_with_table_fallback(
            supabase_client,
            "drivers",
            lambda t: t.select("*").order("created_at", desc=True).execute(),
        )
        for d in (res.data or []):
            if d.get("is_active") is False:
                continue
            phone = format_indian_phone(d.get("phone"))
            name = (d.get("name") or "Delivery Partner").strip()
            k = _key_for(phone, name)
            drivers_by_key[k] = {
                "id": d.get("id") or f"drv-{k}",
                "name": name,
                "phone": phone,
                "vehicle": d.get("vehicle") or "Motorcycle",
                "zone": d.get("zone") or "Metro Operations",
                "franchise_id": d.get("franchise_id"),
                "status": d.get("status") or "ONLINE",
                "active_tasks": 0,
                "rating": float(d.get("rating") or 4.9),
                "today_earnings": 0,
                "completed_trips": 0,
                "is_active": True,
                "created_at": d.get("created_at"),
            }
    except Exception as exc:
        print(f"[DRIVERS FETCH NOTICE] {exc}")

    # 2. Enrich / discover drivers assigned on real orders
    orders = all_orders
    if orders is None:
        try:
            orders_res = (
                supabase_client.table("orders")
                .select("driver_name, driver_phone, driver_vehicle, status, total_amount")
                .execute()
            )
            orders = orders_res.data or []
        except Exception:
            orders = []

    for o in (orders or []):
        raw_phone = (o.get("driver_phone") or "").strip()
        raw_name = (o.get("driver_name") or "").strip()
        if not raw_phone and not raw_name:
            continue
        norm_phone = format_indian_phone(raw_phone)
        k = _key_for(norm_phone, raw_name or "Rider")
        if k not in drivers_by_key:
            drivers_by_key[k] = {
                "id": f"drv-{k}",
                "name": raw_name or "Delivery Partner",
                "phone": norm_phone,
                "vehicle": o.get("driver_vehicle") or "Delivery Vehicle",
                "zone": "Metro Operations",
                "franchise_id": None,
                "status": "OFFLINE",
                "active_tasks": 0,
                "rating": 4.9,
                "today_earnings": 0,
                "completed_trips": 0,
                "is_active": True,
            }
        entry = drivers_by_key[k]
        if raw_name and entry["name"] in ("Delivery Partner", "Rider"):
            entry["name"] = raw_name
        st = o.get("status")
        if st in ["PICKUP_SCHEDULED", "PICKED_UP", "STEAM_IRONING", "QUALITY_CHECK", "OUT_FOR_DELIVERY"]:
            entry["active_tasks"] += 1
            entry["status"] = "ONLINE"
        elif st == "DELIVERED":
            entry["completed_trips"] += 1
            amt = float(o.get("total_amount") or 0)
            entry["today_earnings"] += int(amt * 0.1) or 40

    # 3. Profiles explicitly labeled with Driver role
    try:
        prof_res = supabase_client.table("profiles").select("id, full_name, phone_number").execute()
        for p in (prof_res.data or []):
            p_phone = format_indian_phone(p.get("phone_number"))
            p_name = (p.get("full_name") or "").strip()
            if p_phone and "driver" in p_name.lower():
                k = _key_for(p_phone, p_name)
                if k not in drivers_by_key:
                    drivers_by_key[k] = {
                        "id": f"drv-{k}",
                        "name": p_name,
                        "phone": p_phone,
                        "vehicle": "Delivery Vehicle",
                        "zone": "Metro Operations",
                        "franchise_id": None,
                        "status": "ONLINE",
                        "active_tasks": 0,
                        "rating": 5.0,
                        "today_earnings": 0,
                        "completed_trips": 0,
                        "is_active": True,
                    }
    except Exception:
        pass

    return list(drivers_by_key.values())
