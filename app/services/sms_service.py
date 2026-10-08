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

        # Attempt 1: REST API (https://cloud.smsindiahub.in/api/mt/SendSMS)
        rest_url = f"{self.base_url}/api/mt/SendSMS"
        payload = {
            "Account": {
                "User": self.user,
                "Password": self.password,
                "SenderId": self.sender_id,
                "Channel": "Trans",
                "DCS": "0",
                "FlashSms": "0",
                "Route": self.route
            },
            "Messages": [
                {
                    "Number": normalized_number,
                    "Text": message
                }
            ]
        }
        if self.api_key:
            payload["Account"]["APIKey"] = self.api_key

        # Include DLT parameters if configured
        if self.pe_id:
            payload["Account"]["PEID"] = self.pe_id
        if self.template_id:
            payload["Messages"][0]["TemplateId"] = self.template_id

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.post(
                    rest_url,
                    json=payload,
                    headers={"Content-Type": "application/json"}
                )
                
                if response.status_code == 200:
                    try:
                        res_data = response.json()
                        logger.info(f"SMSIndiaHub REST response: {res_data}")
                        return {
                            "success": True,
                            "simulated": False,
                            "provider": "SMSIndiaHub",
                            "phone": normalized_number,
                            "response": res_data
                        }
                    except Exception:
                        logger.info(f"SMSIndiaHub REST raw text response: {response.text}")
                        return {
                            "success": True,
                            "simulated": False,
                            "provider": "SMSIndiaHub",
                            "phone": normalized_number,
                            "raw_response": response.text
                        }
                else:
                    logger.warning(
                        f"SMSIndiaHub REST returned HTTP {response.status_code}: {response.text}. "
                        f"Attempting fallback to pushsms.aspx..."
                    )
        except Exception as e:
            logger.error(f"SMSIndiaHub REST error: {e}. Trying pushsms.aspx fallback...")

        # Attempt 2: Fallback to pushsms.aspx GET/POST gateway
        fallback_url = f"{self.base_url}/vendorsms/pushsms.aspx"
        params = {
            "user": self.user,
            "password": self.password,
            "msisdn": normalized_number,
            "sid": self.sender_id,
            "msg": message,
            "fl": "0",
            "gwid": self.route
        }
        if self.api_key:
            params["APIKey"] = self.api_key
        if self.pe_id:
            params["peid"] = self.pe_id
        if self.template_id:
            params["templateid"] = self.template_id

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                res2 = await client.get(fallback_url, params=params)
                logger.info(f"SMSIndiaHub pushsms.aspx response: {res2.status_code} - {res2.text}")
                return {
                    "success": res2.status_code == 200,
                    "simulated": False,
                    "provider": "SMSIndiaHub (pushsms)",
                    "phone": normalized_number,
                    "status_code": res2.status_code,
                    "response": res2.text
                }
        except Exception as err:
            logger.error(f"SMSIndiaHub pushsms failed: {err}")
            return {
                "success": False,
                "simulated": False,
                "error": str(err),
                "phone": normalized_number
            }

    async def send_otp_sms(self, phone: str, otp: str) -> Dict[str, Any]:
        """
        Sends an OTP SMS message to customer.
        """
        message = f"Your OTP for IRON 1 login is {otp}. Valid for 5 minutes. Do not share this OTP with anyone."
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
