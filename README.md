# Meter Mitra — Catch Your Electricity Slab Before the Bill Arrives

**Live App:** [https://meter-mitra.amplify.app](https://meter-mitra.amplify.app)

## The Problem

In Maharashtra, every unit above 100 kWh a month costs far more under telescopic residential slabs, and families only find out when the paper bill arrives weeks later. Paper bills are hard to interpret mid-cycle and digital meters cycle through multiple screens, making it difficult to tell how fast consumption is growing until the slab has already been crossed.

## What It Does

The user snaps a photo of their digital electricity meter every day or two. Meter Mitra reads the kWh digits, rejects wrong cycling screens (date/time, `kVAh`, `kW`, `MD`, `PF`, voltage, current, frequency) and impossible reading jumps, and waits until two readings are at least 20 hours apart before projecting month-end units and estimating the bill. If the pace is heading over a slab, it warns early and converts the excess units into plain daily actions (for example, *"Cut geyser use by about 55 min/day"*) in English and Marathi. Daily 8:00 PM IST reminders keep readings coming, one sign-in supports multiple meters (`Home` and `Office`), and a read-only demo account lets anyone explore the full flow without a meter.

## Try Demo (No Account or Meter Required)

1. Open [https://meter-mitra.amplify.app](https://meter-mitra.amplify.app).
2. On the sign-in screen, click **Try demo**.
3. This opens a read-only sample household (`demo-home`, isolated from real accounts) preloaded with 6 meter readings over 12 days, a winter forecast crossing the 100-unit slab, the itemized bill estimate, English + Marathi **What to Cut** suggestions, and the daily alert preview.
4. To test with your own meter, click **Sign In / Create Account**, register with a phone number or email + 4–6 digit PIN, enter your last bill's reading and date, and snap the meter's `kWh` screen.

## AWS Architecture (`ap-south-1`)

- **AWS Amplify Hosting:** Hosts the mobile-first React/Vite PWA from GitHub `main` ([amplify.yml](amplify.yml)).
- **Amazon API Gateway (HTTP API) + AWS Lambda (Python 3.12):** Powers account auth, multi-meter CRUD, OCR validation, 20-hour recency-weighted forecasting, dynamic tariff calculations, and daily alert checks.
- **Amazon S3:** Stores meter photos uploaded via short-lived presigned URLs from the browser (resized to 1600px JPEG client-side).
- **Amazon Rekognition (`DetectText`):** Extracts meter digits and checks nearby unit labels (`kWh` vs `kVAh`/`kW`/`MD`/`PF`).
- **Amazon Bedrock (Designed Fallback):** An Amazon Bedrock Vision fallback (`converse`) is implemented in code, though Bedrock model access is disabled on the deployment AWS account so uncertain or unconfirmed reads are presented to the user for confirmation.
- **Amazon DynamoDB:** Stores accounts, meter setups, meter readings, and utility tariff tables (`Users`, `Readings`, `Tariffs`) so tariffs live as data rather than hardcoded constants.
- **Amazon EventBridge + Amazon SNS:** Schedules daily 8:00 PM IST checks via `DailySchedulerLambda` and publishes per-user email notifications filtered by subscriber address (email used instead of India SMS, which requires TRAI DLT registration).
- **Amazon CloudWatch:** Collects Lambda execution logs and structured diagnostic errors.
- **AWS CDK:** Defines and deploys the backend stack ([infra/lib/meter-mitra-stack.ts](infra/lib/meter-mitra-stack.ts)).

## How to Run

### Run Locally (No AWS Credentials Needed)

1. Run the backend test suite (37 unit & integration tests with mocked AWS clients):
   ```bash
   python3 -m unittest discover -s backend/tests -v
   ```
2. Start both the local Python API server (`http://127.0.0.1:8000`) and Vite frontend (`http://127.0.0.1:5173`):
   ```bash
   ./scripts/dev.sh
   ```
3. Or run only the local frontend pointed at the deployed AWS API:
   ```bash
   ./scripts/dev.sh aws
   ```

### Deploy Backend with AWS CDK

1. Authenticate with the AWS CLI, install CDK dependencies, and deploy:
   ```bash
   cd infra
   npm install
   npx cdk deploy
   ```
2. Seed the DynamoDB `Tariffs` table using the stack output table names:
   ```bash
   TARIFFS_TABLE=<TariffsTableName> USERS_TABLE=<UsersTableName> READINGS_TABLE=<ReadingsTableName> \
   python3 backend/seed_tariffs.py --fac 0.0
   ```

## Known Limits

- **Bedrock Vision fallback is inactive on the live account:** The `converse` vision fallback is implemented in [`backend/lambdas/ocr_service.py`](backend/lambdas/ocr_service.py), but Bedrock model access is disabled on the live AWS account (`Error 002`), so uncertain glare photos fall back to the user confirming or editing Rekognition's reading in the modal.
- **Display glare & faint decimal dots:** Heavy plastic cover glare or scratches on 5+1 LCDs can still misread a digit or hide the `kWh` label, requiring the user to tick the `kWh` confirmation checkbox or correct the digit before saving.
- **Tariff scope:** Built and verified for MSEDCL residential (`LT-I`) and commercial (`LT-II`) slabs; Goa Electricity Department (`LTDS-II`) is included as data in DynamoDB as an approximate second-utility example rather than a complete state billing engine.
- **Daily email alerts:** SNS email subscribers must click the AWS confirmation link before scheduled alerts arrive, and live email delivery depends on subscriber confirmation.

## Transparency Note

The core prototype idea was sketched prior to the hackathon start (visible in the early git history). During the event, I built multi-user account sign-in with salted PIN hashing, per-account multiple meters (`Home` and `Office`), the read-only `demo-home` mode, relaxed `kWh` unit confirmation, OCR decimal/scratched-digit recovery, the Goa utility tariff table, and the live AWS CDK + Amplify deployment.
