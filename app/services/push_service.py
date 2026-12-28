import base64
import glob
import hashlib
import json
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from app.config import settings
from app.utils.ops_store import exec_with_table_fallback, format_indian_phone, phone_last10

try:
    import firebase_admin
    from firebase_admin import credentials, messaging
except Exception:  # pragma: no cover - optional runtime safeguard
    firebase_admin = None
    credentials = None
    messaging = None


ALLOWED_ROLES = {"CUSTOMER", "DRIVER", "VENDOR", "ADMIN"}

CHANNEL_DRIVER_PICKUP = "iron1_rider_pickup_alerts_v2"
CHANNEL_VENDOR_ORDER = "iron1_workshop_order_alerts_v2"
CHANNEL_CUSTOMER_ORDER = "iron1_customer_order_alerts_v1"

STATUS_COPY = {
    "PLACED": ("Order Placed", "Your IRON 1 pickup request {order_number} is confirmed."),
    "PICKUP_SCHEDULED": ("Rider Assigned!", "{driver_name} will collect order {order_number} during {pickup_slot}."),
    "PICKED_UP": ("Clothes Picked Up", "Order {order_number} collected cleanly{bag_suffix} and heading to hub."),
    "STEAM_IRONING": ("Steam Ironing Started", "Your garments for {order_number} are being steam pressed."),
    "QUALITY_CHECK": ("Quality Check Passed", "Order {order_number} passed crispness & hygiene check."),
    "OUT_FOR_DELIVERY": ("Out for Delivery!", "{driver_name} is on the way with {order_number}{otp_suffix}."),
    "DELIVERED": ("Delivered Clean & Crisp", "Order {order_number} has been delivered. Thank you for choosing IRON 1!"),
    "CANCELLED": ("Order Cancelled", "Order {order_number} was cancelled."),
}


class PushService:
    """Manages FCM device tokens and dispatches background/lock-screen push notifications."""

    def __init__(self) -> None:
        self._app = None
        self._project_id: Optional[str] = None
        self._init_error: Optional[str] = None
        self._attempted = False

    def _load_service_account_dict(self) -> Optional[Dict[str, Any]]:
        raw_env = (settings.FIREBASE_SERVICE_ACCOUNT_JSON or os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON") or "").strip()
        if raw_env:
            if not raw_env.startswith("{"):
                try:
                    decoded = base64.b64decode(raw_env).decode("utf-8").strip()
                    if decoded.startswith("{"):
                        raw_env = decoded
                except Exception:
                    pass
            try:
                data = json.loads(raw_env)
                if isinstance(data, dict) and data.get("private_key"):
                    # Handle escaped newlines in Railway env variables cleanly
                    if "\\n" in data["private_key"]:
                        data["private_key"] = data["private_key"].replace("\\n", "\n")
                    return data
            except Exception as exc:
                self._init_error = f"Invalid FIREBASE_SERVICE_ACCOUNT_JSON: {exc}"
                return None

        backend_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
        candidate_paths: List[str] = []
        if settings.FIREBASE_SERVICE_ACCOUNT_PATH:
            candidate_paths.append(settings.FIREBASE_SERVICE_ACCOUNT_PATH)
        candidate_paths.append(os.path.join(backend_root, "firebase-service-account.json"))
        candidate_paths.extend(glob.glob(os.path.join(backend_root, "*firebase-adminsdk*.json")))

        for path in candidate_paths:
            if path and os.path.isfile(path):
                try:
                    with open(path, "r", encoding="utf-8") as fh:
                        data = json.load(fh)
                    if isinstance(data, dict) and data.get("private_key"):
                        return data
                except Exception as exc:
                    self._init_error = f"Failed reading {os.path.basename(path)}: {exc}"
                    return None
        return None

    def _ensure_initialized(self) -> bool:
        if self._app is not None:
            return True
        if firebase_admin is None or credentials is None or messaging is None:
            self._init_error = "firebase-admin package is not installed"
            return False

        # Re-check env dynamically in case env was updated without re-instantiating
        sa_info = self._load_service_account_dict()
        if not sa_info:
            if not self._attempted:
                self._attempted = True
                if not self._init_error:
                    self._init_error = "FIREBASE_SERVICE_ACCOUNT_JSON is not configured"
            return False

        try:
            try:
                self._app = firebase_admin.get_app()
            except ValueError:
                cred = credentials.Certificate(sa_info)
                self._app = firebase_admin.initialize_app(cred)
            self._project_id = sa_info.get("project_id")
            self._init_error = None
            return True
        except Exception as exc:
            self._init_error = str(exc)
            return False

    def is_configured(self) -> bool:
        return self._ensure_initialized()

    def status(self) -> Dict[str, Any]:
        configured = self._ensure_initialized()
        return {
            "configured": configured,
            "project_id": self._project_id,
            "error": None if configured else self._init_error,
        }

    @staticmethod
    def _token_id(app_role: str, fcm_token: str) -> str:
        digest = hashlib.sha256(f"{app_role}:{fcm_token}".encode("utf-8")).hexdigest()[:24]
        return f"fcm-{app_role.lower()}-{digest}"

    def register_token(
        self,
        supabase_client: Any,
        *,
        app_role: str,
        fcm_token: str,
        user_id: str = "",
        phone: str = "",
        platform: str = "android",
        device_name: str = "",
    ) -> Optional[Dict[str, Any]]:
        if not supabase_client:
            return None
        role = (app_role or "").strip().upper()
        token = (fcm_token or "").strip()
        if role not in ALLOWED_ROLES or not token:
            return None

        now_iso = datetime.now(timezone.utc).isoformat()
        digits10 = phone_last10(phone)
        clean_phone = format_indian_phone(phone) or (phone or "").strip()
        rec_id = self._token_id(role, token)

        record = {
            "id": rec_id,
            "app_role": role,
            "user_id": (user_id or "").strip(),
            "phone": clean_phone,
            "phone_last10": digits10,
            "fcm_token": token,
            "platform": (platform or "android").strip().lower(),
            "device_name": (device_name or "").strip(),
            "is_active": True,
            "updated_at": now_iso,
        }

        try:
            existing = exec_with_table_fallback(
                supabase_client,
                "device_tokens",
                lambda t: t.select("*").eq("id", rec_id).limit(1).execute(),
            )
            if existing.data:
                upd = exec_with_table_fallback(
                    supabase_client,
                    "device_tokens",
                    lambda t: t.update(record).eq("id", rec_id).execute(),
                )
                return upd.data[0] if upd.data else record
            ins_rec = {**record, "created_at": now_iso}
            ins = exec_with_table_fallback(
                supabase_client,
                "device_tokens",
                lambda t: t.insert(ins_rec).execute(),
            )
            return ins.data[0] if ins.data else ins_rec
        except Exception as exc:
            print(f"[PUSH TOKEN REGISTER NOTICE] {exc}")
            return None

    def unregister_token(
        self,
        supabase_client: Any,
        *,
        app_role: Optional[str] = None,
        fcm_token: Optional[str] = None,
        user_id: Optional[str] = None,
        phone: Optional[str] = None,
    ) -> int:
        if not supabase_client:
            return 0
        now_iso = datetime.now(timezone.utc).isoformat()
        role = (app_role or "").strip().upper()
        token = (fcm_token or "").strip()
        uid = (user_id or "").strip()
        digits10 = phone_last10(phone)

        try:
            def _run_update(t):
                q = t.update({"is_active": False, "updated_at": now_iso})
                if role in ALLOWED_ROLES:
                    q = q.eq("app_role", role)
                if token:
                    q = q.eq("fcm_token", token)
                elif uid:
                    q = q.eq("user_id", uid)
                elif digits10:
                    q = q.eq("phone_last10", digits10)
                else:
                    return None
                return q.execute()

            res = exec_with_table_fallback(supabase_client, "device_tokens", _run_update)
            return len(res.data or []) if res else 0
        except Exception as exc:
            print(f"[PUSH TOKEN UNREGISTER NOTICE] {exc}")
            return 0

    def get_role_counts(self, supabase_client: Any) -> Dict[str, int]:
        counts = {r: 0 for r in ALLOWED_ROLES}
        if not supabase_client:
            return counts
        try:
            res = exec_with_table_fallback(
                supabase_client,
                "device_tokens",
                lambda t: t.select("app_role, is_active").eq("is_active", True).execute(),
            )
            for row in (res.data or []):
                r = (row.get("app_role") or "").upper()
                if r in counts:
                    counts[r] += 1
        except Exception:
            pass
        return counts

    def _fetch_tokens(
        self,
        supabase_client: Any,
        app_role: str,
        *,
        user_ids: Optional[List[str]] = None,
        phone: Optional[str] = None,
    ) -> List[str]:
        if not supabase_client:
            return []
        role = app_role.strip().upper()
        try:
            res = exec_with_table_fallback(
                supabase_client,
                "device_tokens",
                lambda t: t.select("*").eq("app_role", role).eq("is_active", True).execute(),
            )
            rows = res.data or []
        except Exception as exc:
            print(f"[PUSH FETCH TOKENS NOTICE] {exc}")
            return []

        uid_set = {u.strip() for u in (user_ids or []) if u and u.strip()}
        target_phone10 = phone_last10(phone)

        matched: List[str] = []
        seen = set()
        for row in rows:
            token = (row.get("fcm_token") or "").strip()
            if not token or token in seen:
                continue
            if uid_set or target_phone10:
                row_uid = (row.get("user_id") or "").strip()
                row_p10 = (row.get("phone_last10") or phone_last10(row.get("phone"))).strip()
                uid_hit = bool(uid_set and row_uid in uid_set)
                phone_hit = bool(target_phone10 and row_p10 == target_phone10)
                if not (uid_hit or phone_hit):
                    continue
            seen.add(token)
            matched.append(token)
        return matched

    def send_to_tokens(
        self,
        supabase_client: Any,
        tokens: List[str],
        *,
        title: str,
        body: str,
        data: Optional[Dict[str, Any]] = None,
        channel_id: str,
        android_priority: str = "high",
        tag: Optional[str] = None,
    ) -> Dict[str, Any]:
        unique_tokens = [t.strip() for t in dict.fromkeys(tokens) if t and t.strip()]
        if not unique_tokens:
            return {"sent": 0, "failed": 0, "reason": "no_registered_tokens"}
        if not self._ensure_initialized():
            return {"sent": 0, "failed": 0, "reason": self._init_error or "fcm_not_configured"}

        str_data = {str(k): str(v) for k, v in (data or {}).items() if v is not None}
        str_data.setdefault("title", title)
        str_data.setdefault("body", body)
        str_data.setdefault("click_action", "FLUTTER_NOTIFICATION_CLICK")

        msg = messaging.MulticastMessage(
            tokens=unique_tokens,
            notification=messaging.Notification(title=title, body=body),
            data=str_data,
            android=messaging.AndroidConfig(
                priority="high",
                ttl=timedelta(hours=1),
                notification=messaging.AndroidNotification(
                    title=title,
                    body=body,
                    channel_id=channel_id,
                    sound="default",
                    priority=android_priority,
                    visibility="public",
                    click_action="FLUTTER_NOTIFICATION_CLICK",
                    tag=tag,
                ),
            ),
        )

        try:
            batch_resp = messaging.send_each_for_multicast(msg)
            # Clean up dead/unregistered tokens automatically
            for idx, resp in enumerate(batch_resp.responses):
                if not resp.success and resp.exception is not None:
                    err_str = str(resp.exception).lower()
                    if "unregistered" in err_str or "not registered" in err_str or "requested entity was not found" in err_str:
                        self.unregister_token(supabase_client, fcm_token=unique_tokens[idx])
            return {
                "sent": batch_resp.success_count,
                "failed": batch_resp.failure_count,
                "total": len(unique_tokens),
            }
        except Exception as exc:
            print(f"[PUSH SEND ERROR] {exc}")
            return {"sent": 0, "failed": len(unique_tokens), "error": str(exc)}

    def notify_workshop_new_order(self, supabase_client: Any, order: Dict[str, Any]) -> Dict[str, Any]:
        tokens = self._fetch_tokens(supabase_client, "VENDOR")
        order_number = order.get("order_number") or order.get("id") or "New Order"
        snap = order.get("address_snapshot") or {}
        customer_name = snap.get("name") or snap.get("full_name") or "Customer"
        pickup_date = order.get("pickup_date") or "Today"
        pickup_slot = order.get("pickup_slot") or ""
        service_name = order.get("service_name") or "Steam Iron"

        title = f"New Pickup Scheduled ({order_number})"
        body = f"{customer_name} • {pickup_date} {pickup_slot} • {service_name}. Tap to assign rider."
        return self.send_to_tokens(
            supabase_client,
            tokens,
            title=title,
            body=body,
            channel_id=CHANNEL_VENDOR_ORDER,
            android_priority="max",
            tag=f"order-{order.get('id', order_number)}",
            data={
                "type": "NEW_ORDER",
                "order_id": order.get("id") or "",
                "order_number": order_number,
                "status": order.get("status") or "PLACED",
                "customer_name": customer_name,
                "service_name": service_name,
                "pickup_date": pickup_date,
                "pickup_slot": pickup_slot,
            },
        )

    def notify_driver_pickup_assigned(self, supabase_client: Any, order: Dict[str, Any]) -> Dict[str, Any]:
        driver_phone = (order.get("driver_phone") or "").strip()
        tokens = self._fetch_tokens(supabase_client, "DRIVER", phone=driver_phone if driver_phone else None)
        if not tokens and driver_phone:
            # If assigned driver hasn't logged into the new build yet, fall back cleanly only if unassigned;
            # keep isolation strict when a phone was supplied.
            return {"sent": 0, "failed": 0, "reason": "assigned_driver_no_token"}

        order_number = order.get("order_number") or order.get("id") or "Pickup"
        snap = order.get("address_snapshot") or {}
        customer_name = snap.get("name") or snap.get("full_name") or "Customer"
        pickup_date = order.get("pickup_date") or "Today"
        pickup_slot = order.get("pickup_slot") or ""
        addr_line = ", ".join(p for p in [snap.get("flat_no"), snap.get("street_address"), snap.get("city")] if p)

        title = f"New Doorstep Pickup ({order_number})"
        body = f"{customer_name} • {pickup_date} {pickup_slot}" + (f"\n{addr_line}" if addr_line else "")
        return self.send_to_tokens(
            supabase_client,
            tokens,
            title=title,
            body=body,
            channel_id=CHANNEL_DRIVER_PICKUP,
            android_priority="max",
            tag=f"pickup-{order.get('id', order_number)}",
            data={
                "type": "PICKUP_ASSIGNED",
                "ring": "true",
                "order_id": order.get("id") or "",
                "order_number": order_number,
                "status": order.get("status") or "PICKUP_SCHEDULED",
                "customer_name": customer_name,
                "pickup_date": pickup_date,
                "pickup_slot": pickup_slot,
                "address": addr_line,
            },
        )

    def notify_driver_delivery_assigned(self, supabase_client: Any, order: Dict[str, Any]) -> Dict[str, Any]:
        driver_phone = (order.get("driver_phone") or "").strip()
        tokens = self._fetch_tokens(supabase_client, "DRIVER", phone=driver_phone if driver_phone else None)
        order_number = order.get("order_number") or order.get("id") or "Delivery"
        snap = order.get("address_snapshot") or {}
        customer_name = snap.get("name") or snap.get("full_name") or "Customer"
        addr_line = ", ".join(p for p in [snap.get("flat_no"), snap.get("street_address"), snap.get("city")] if p)

        title = f"Ready for Delivery ({order_number})"
        body = f"Deliver to {customer_name}" + (f" • {addr_line}" if addr_line else "")
        return self.send_to_tokens(
            supabase_client,
            tokens,
            title=title,
            body=body,
            channel_id=CHANNEL_DRIVER_PICKUP,
            android_priority="max",
            tag=f"delivery-{order.get('id', order_number)}",
            data={
                "type": "DELIVERY_ASSIGNED",
                "ring": "true",
                "order_id": order.get("id") or "",
                "order_number": order_number,
                "status": "OUT_FOR_DELIVERY",
                "customer_name": customer_name,
                "address": addr_line,
            },
        )

    def notify_customer_order_status(self, supabase_client: Any, order: Dict[str, Any]) -> Dict[str, Any]:
        snap = order.get("address_snapshot") or {}
        customer_phone = snap.get("phone") or ""
        user_id = (order.get("user_id") or "").strip()

        user_ids: List[str] = [user_id] if user_id else []
        d10 = phone_last10(customer_phone)
        if not d10 and user_id:
            try:
                p_res = supabase_client.table("profiles").select("phone_number").eq("id", user_id).limit(1).execute()
                if p_res.data:
                    d10 = phone_last10(p_res.data[0].get("phone_number"))
            except Exception:
                pass

        tokens = self._fetch_tokens(
            supabase_client,
            "CUSTOMER",
            user_ids=user_ids,
            phone=d10 if len(d10) == 10 else None,
        )
        if not tokens:
            return {"sent": 0, "failed": 0, "reason": "no_customer_token"}

        status = order.get("status") or "PLACED"
        order_number = order.get("order_number") or order.get("id") or "Your Order"
        driver_name = (order.get("driver_name") or "").strip() or "Our rider"
        pickup_slot = order.get("pickup_slot") or "your chosen slot"
        bag_tag = (order.get("bag_tag") or "").strip()
        delivery_otp = (order.get("delivery_otp") or "").strip()

        tpl_title, tpl_body = STATUS_COPY.get(
            status,
            (f"Order {order_number} Updated", "Status updated to {status}."),
        )
        body = tpl_body.format(
            order_number=order_number,
            driver_name=driver_name,
            pickup_slot=pickup_slot,
            bag_suffix=f" ({bag_tag})" if bag_tag else "",
            otp_suffix=f". Delivery OTP: {delivery_otp}" if delivery_otp else "",
            status=status.replace("_", " ").title(),
        )
        title = tpl_title.format(order_number=order_number)

        return self.send_to_tokens(
            supabase_client,
            tokens,
            title=title,
            body=body,
            channel_id=CHANNEL_CUSTOMER_ORDER,
            android_priority="high",
            tag=f"customer-{order.get('id', order_number)}",
            data={
                "type": "ORDER_STATUS",
                "order_id": order.get("id") or "",
                "order_number": order_number,
                "status": status,
                "bag_tag": bag_tag,
                "delivery_otp": delivery_otp,
            },
        )


push_service = PushService()
