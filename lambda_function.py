"""
Offgrid-AI: Satellite Weather SMS Bot (AWS Lambda - Python 3.12)

Receives inbound GPS coordinates via AWS End User Messaging SMS -> Amazon SNS,
fetches the current conditions and 2-day forecast from the Open-Meteo API,
formats a plain-text GSM-7 reply strictly under 160 characters (for iOS 18+
Messages via satellite), and sends the SMS reply back to the sender.

Environment Variables:
  ORIGINATION_IDENTITY  AWS Toll-Free phone number ID (phone-...), ARN, or E.164
  DRY_RUN               Set to "true" to log replies without calling send_text_message
"""

import datetime
import json
import os
import re
import urllib.parse
import urllib.request
import boto3
from botocore.exceptions import ClientError

# Initialize the AWS End User Messaging SMS client outside the handler for reuse
sms_client = boto3.client("pinpoint-sms-voice-v2")

ORIGINATION_IDENTITY = os.environ.get("ORIGINATION_IDENTITY", "")
DRY_RUN = os.environ.get("DRY_RUN", "false").lower() == "true"

# Brand prefix required for US Toll-Free carrier compliance
BRAND_PREFIX = "Offgrid-AI:"


def extract_incoming_sms(event):
    """
    Extract sender phone number and message text.
    Supports both real Amazon SNS trigger payloads and direct Lambda Test JSON.
    """
    if "Records" in event and event["Records"]:
        raw_msg = event["Records"][0]["Sns"]["Message"]
        payload = json.loads(raw_msg) if isinstance(raw_msg, str) else raw_msg
    else:
        payload = event

    return (
        payload.get("originationNumber", ""),
        payload.get("messageBody", "").strip(),
    )


def parse_coords(text):
    """
    Parse decimal latitude and longitude from text (e.g., '37.33,-121.88').
    Returns a (lat, lon) tuple rounded to 4 decimals, or None if invalid.
    """
    match = re.search(r"(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)", text)
    if not match:
        return None

    lat, lon = float(match.group(1)), float(match.group(2))
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None

    return round(lat, 4), round(lon, 4)


def weather_flag(code):
    """
    Map Open-Meteo WMO weather codes to short ASCII/GSM-7 severity flags.
    No emojis are used so messages stay single-segment under 160 characters.
    """
    if code in (95, 96, 99):
        return " !STRM"
    if code in (71, 73, 75, 77, 85, 86):
        return " !SNOW"
    if code in (56, 57, 66, 67):
        return " !ICE"
    if code in (65, 82):
        return " !HVYRN"
    return ""


def fetch_forecast_sms(lat, lon):
    """
    Query Open-Meteo for current weather and a 2-day daily forecast,
    returning a compact GSM-7 string capped at 160 characters.
    """
    params = urllib.parse.urlencode(
        {
            "latitude": lat,
            "longitude": lon,
            "current": "temperature_2m,wind_speed_10m,weather_code",
            "daily": (
                "temperature_2m_max,temperature_2m_min,"
                "precipitation_probability_max,weather_code"
            ),
            "temperature_unit": "fahrenheit",
            "wind_speed_unit": "mph",
            "timezone": "auto",
            "forecast_days": 2,
        }
    )
    url = f"https://api.open-meteo.com/v1/forecast?{params}"

    with urllib.request.urlopen(url, timeout=8) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    curr = data["current"]
    now_temp = round(curr["temperature_2m"])
    now_wind = round(curr["wind_speed_10m"])
    now_flag = weather_flag(curr.get("weather_code", 0))

    daily = data["daily"]
    parts = [f"{BRAND_PREFIX} Now {now_temp}F W{now_wind}mph{now_flag}"]

    for i in range(min(2, len(daily["time"]))):
        day_label = datetime.date.fromisoformat(daily["time"][i]).strftime("%a")
        lo = round(daily["temperature_2m_min"][i])
        hi = round(daily["temperature_2m_max"][i])
        pop = round(daily["precipitation_probability_max"][i] or 0)
        flag = weather_flag(daily["weather_code"][i])
        parts.append(f"{day_label} {lo}-{hi}F {pop}%{flag}")

    msg = " | ".join(parts)

    # Hard cap at 160 characters for single-segment GSM-7 satellite delivery
    return msg[:157] + "..." if len(msg) > 160 else msg


def lambda_handler(event, context):
    """Main AWS Lambda entry point."""
    sender, body = extract_incoming_sms(event)
    coords = parse_coords(body)

    if not coords:
        reply = (
            f"{BRAND_PREFIX} Bad coords. Reply lat,lon e.g. 37.33,-121.88. "
            "STOP to opt out."
        )
    else:
        lat, lon = coords
        try:
            reply = fetch_forecast_sms(lat, lon)
        except Exception as e:
            reply = f"{BRAND_PREFIX} Weather API error ({type(e).__name__}). Try again."

    # Logged to CloudWatch and visible in the Lambda Console Test output
    print(f"TO: {sender} | LEN: {len(reply)} chars")
    print(f"SMS_BODY: {reply}")

    sms_status = "skipped_dry_run"
    if sender and ORIGINATION_IDENTITY and not DRY_RUN:
        try:
            res = sms_client.send_text_message(
                DestinationPhoneNumber=sender,
                OriginationIdentity=ORIGINATION_IDENTITY,
                MessageBody=reply,
                MessageType="TRANSACTIONAL",
            )
            sms_status = f"sent:{res.get('MessageId')}"
        except ClientError as e:
            # Prevents crashes while toll-free registration is still pending
            sms_status = f"sms_pending_or_error:{e.response['Error']['Message']}"
    elif not ORIGINATION_IDENTITY:
        sms_status = "missing_ORIGINATION_IDENTITY_env_var"

    return {
        "statusCode": 200,
        "charCount": len(reply),
        "smsBody": reply,
        "smsStatus": sms_status,
    }