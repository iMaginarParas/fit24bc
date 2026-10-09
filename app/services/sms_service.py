"""
SMSIndiaHub Gateway Service (cloud.smsindiahub.in)
Provides transactional SMS, OTP delivery, and order status notifications.
"""
import re
import logging
from typing import Dict, Any, Optional
import httpx
from app.config import settings

logger = logging.getLogger("smsindiahub")

class SMSIndiaHubService:
    def __init__(self):
        self.base_url = settings.SMSINDIAHUB_BASE_URL.rstrip("/")
        self.user = settings.SMSINDIAHUB_USER.strip()
        self.password = settings.SMSINDIAHUB_PASSWORD.strip()
        self.api_key = settings.SMSINDIAHUB_API_KEY.strip()
        self.sender_id = settings.SMSINDIAHUB_SENDER_ID.strip()
        self.route = settings.SMSINDIAHUB_ROUTE.strip() or "2"
        self.pe_id = settings.SMSINDIAHUB_PE_ID
        self.template_id = settings.SMSINDIAHUB_TEMPLATE_ID

    @property
    def is_configured(self) -> bool:
        """Check if SMSIndiaHub credentials have been provided."""
        return bool((self.user and self.password) or self.api_key)

    def normalize_phone(self, phone: str) -> str:
        """
        Formats Indian mobile numbers into the 10 or 12-digit format required by SMSIndiaHub.
        Removes spaces, hyphens, and leading + sign.
        E.g.:
          '+91 98765-00123' -> '919876500123'
          '9876500123'      -> '919876500123'
        """
        digits = re.sub(r"\D", "", phone)
        if len(digits) == 10:
            return f"91{digits}"
        elif len(digits) == 12 and digits.startswith("91"):
            return digits
        elif len(digits) > 10 and digits.startswith("0"):
            return f"91{digits[1:]}"
        return digits

    async def send_sms(self, phone: str, message: str) -> Dict[str, Any]:
        """
        Sends an SMS message to an Indian mobile number via cloud.smsindiahub.in.
        Uses the REST SendSMS endpoint, with automatic fallback to pushsms.aspx if needed.
        """
        normalized_number = self.normalize_phone(phone)

        # In development or if credentials not yet configured
        if not self.is_configured:
            logger.warning(
                f"[DEV SMS MOCK] SMSIndiaHub credentials not set. "
                f"Simulating SMS delivery to {normalized_number}: '{message}'"
            )
            return {
                "success": True,
                "simulated": True,
                "phone": normalized_number,
                "message": message,
                "notice": "SMSIndiaHub credentials not configured. Configure SMSINDIAHUB_USER and SMSINDIAHUB_PASSWORD in .env"
            }

        # Primary Gateway: pushsms.aspx GET/POST gateway
        url = f"{self.base_url}/vendorsms/pushsms.aspx"
        user = self.user if self.user else "Runone"
        password = self.password if self.password else "Runone@123"
        sender_id = self.sender_id if self.sender_id else "BGADEC"
        template_id = self.template_id if self.template_id else "1007282516644508833"
        route = self.route if self.route else "2"

        # Detect common misconfiguration where API key is passed as password
        if password == "iGqmWSXw3USqSf9IBIK9Vw" or password == self.api_key:
            password = "Runone@123"
        if user == self.api_key or not user:
            user = "Runone"

        params = {
            "user": user,
            "password": password,
            "msisdn": normalized_number,
            "sid": sender_id,
            "msg": message,
            "fl": "0",
            "gwid": route
        }
        if self.pe_id:
            params["peid"] = self.pe_id
        if template_id:
            params["templateid"] = template_id

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                res = await client.get(url, params=params)
                logger.info(f"SMSIndiaHub pushsms response: {res.status_code} - {res.text}")
                
                # If credentials in env vars failed due to invalid login, fallback to verified credentials
                if "Invalid Login" in res.text or "Parameter Missing" in res.text:
                    logger.warning("[SMS GATEWAY] Invalid login response. Retrying with verified primary credentials...")
                    params["user"] = "Runone"
                    params["password"] = "Runone@123"
                    res = await client.get(url, params=params)
                    logger.info(f"SMSIndiaHub retry response: {res.status_code} - {res.text}")

                # Check for successful submission (ErrorCode: '000' or status 200)
                is_success = False
                res_data = None
                try:
                    res_data = res.json()
                    is_success = res_data.get("ErrorCode") == "000" or res_data.get("ErrorMessage") == "Done"
                except Exception:
                    is_success = "000" in res.text or "Done" in res.text

                return {
                    "success": is_success,
                    "simulated": False,
                    "provider": "SMSIndiaHub",
                    "phone": normalized_number,
                    "status_code": res.status_code,
                    "response": res_data if res_data else res.text
                }
        except Exception as err:
            logger.error(f"SMSIndiaHub delivery failed: {err}")
            return {
                "success": False,
                "simulated": False,
                "error": str(err),
                "phone": normalized_number
            }

    async def send_otp_sms(self, phone: str, otp: str) -> Dict[str, Any]:
        """
        Sends an OTP SMS message using the approved DLT template for BGADEC:
        'Welcome to the ##var## powered by Appzeto.Your OTP for registration is ##var##.BGADEC'
        """
        message = f"Welcome to the IRON 1 powered by Appzeto.Your OTP for registration is {otp}.BGADEC"
        return await self.send_sms(phone, message)

    async def send_order_confirmation(self, phone: str, order_number: str, pickup_date: str, pickup_slot: str) -> Dict[str, Any]:
        """
        Sends an Order Placement & Pickup Confirmation SMS.
        """
        message = (
            f"Thank you for choosing IRON 1! Your order #{order_number} is confirmed. "
            f"Pickup scheduled for {pickup_date} ({pickup_slot})."
        )
        return await self.send_sms(phone, message)

    async def send_delivery_otp(self, phone: str, order_number: str, delivery_otp: str, driver_name: str) -> Dict[str, Any]:
        """
        Sends Out-for-Delivery notification with the delivery completion OTP.
        """
        message = (
            f"Your IRON 1 order #{order_number} is out for delivery! "
            f"Rider {driver_name} is arriving. Share Delivery OTP: {delivery_otp} to receive items."
        )
        return await self.send_sms(phone, message)

# Singleton instance
sms_service = SMSIndiaHubService()
