# Offgrid-AI: Satellite Weather SMS Bot

A lightweight, low-cost serverless weather bot built on AWS to deliver compact 2-day forecasts over **iPhone Messages via satellite (iOS 18+)** when off-grid.

Users text GPS coordinates (`lat,lon`) to a dedicated US Toll-Free number and receive a single-segment, plain-text (GSM-7, `<160` characters, no emojis) forecast reply powered by [Open-Meteo](https://open-meteo.com/).

## Architecture

```text
iPhone (Satellite SMS)
   │  "37.33,-121.88"
   ▼
AWS End User Messaging SMS (Two-way Toll-Free)
   │
   ▼
Amazon SNS Topic (WeatherBotInbound)
   │
   ▼
AWS Lambda (Python 3.12 - lambda_function.py) ──▶ Open-Meteo Forecast API
   │
   ▼
AWS End User Messaging SMS (SendTextMessage) ──▶ iPhone
```

## Example Output

```text
Offgrid-AI: Now 39F W4mph | Thu 28-39F 0% | Fri 30-47F 0%
```

Severe conditions append compact ASCII flags (`!STRM`, `!SNOW`, `!ICE`, `!HVYRN`).

## Deployment Notes

1. **Lambda Configuration**
   * Runtime: `Python 3.12`
   * IAM: Attach `iam_policy.json` (`AllowSendTextMessage`) as an inline policy to the Lambda execution role.
   * Environment Variables:
     * `ORIGINATION_IDENTITY`: Your AWS Toll-Free Phone Number ID (`phone-...`), ARN, or E.164 number.
     * `DRY_RUN`: Optional (`true` / `false`). When `true`, skips outbound SMS calls and logs the formatted message.
2. **Two-Way SMS**
   * Configure your US Toll-Free number in **AWS End User Messaging SMS** to forward inbound messages to an Amazon SNS standard topic (`WeatherBotInbound`) using **Use SNS topic policies**.
   * Subscribe the Lambda function to that SNS topic.
3. **Toll-Free Compliance**
   * Host public `privacy.html` and `terms.html` pages via GitHub Pages.
   * Ensure all message samples and replies include the registered brand name (`Offgrid-AI`) plus `HELP`/`STOP` disclosures.

## Repository Contents

* `lambda_function.py` — Main AWS Lambda handler (Python 3.12)
* `test_event.json` — Sample payload for Lambda Console testing
* `iam_policy.json` — Least-privilege inline IAM policy for Lambda
* `privacy.html` — GitHub Pages privacy policy (carrier compliance)
* `terms.html` — GitHub Pages terms & conditions (carrier compliance)