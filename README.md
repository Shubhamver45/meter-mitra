# Meter Mitra — Catch Winter Bill Shocks Before the Bill Arrives

**Theme: Build for Winter, Run It on AWS**

Every winter morning in Maharashtra, geysers, immersion rods, and room heaters quietly push households across MSEDCL's **100-unit tariff slab**—where the marginal rate jumps from **₹5.56/unit to ₹12.40/unit** (plus 16% electricity duty, over **2.2×** per extra unit). Families only discover the shock when the bill arrives weeks later.

**Meter Mitra** is built for the *"before the bill"* moment:
1. **30-Second Setup:** Enter your last paper bill's meter reading, reading date, and connection phase.
2. **Snap & Read (The Hard Part):** Upload a phone photo of the digital meter. The frontend shrinks wide photos to `1600px` JPEG, uploads to S3 via a presigned URL, verifies upload arrival (`head_object` retries), runs **Amazon Rekognition `DetectText`**, and falls back to **Amazon Bedrock Vision** (`converse`) when meter-box glare lowers confidence. Rejects non-kWh cycling screens (`kVAh`, `kW`, `MD`, `PF`, date/time like `15.12` or `12 12 26`) and enforces sanity checks (`< last reading`, `> 50 units/day`).
3. **Honest Forecast:** Waits until at least two readings are `>= 20 hours` apart, then projects month-end units using recency-weighted daily consumption (`recent units/day × days left + units used`).
4. **MSEDCL Dynamic Tariffs:** Calculates estimated bills using **MERC Case No. 75 of 2025** telescopic slabs, pro-rata `cycleDays / 30` scaling, fixed charges, wheeling (`₹1.60/kWh`), FAC, and `16%` duty stored in **DynamoDB** (never hardcoded).
5. **"What to Cut" in Plain Language:** Converts excess units into concrete daily habits for ticked appliances (e.g., *"Cut geyser use by about 45 min/day"*) with Marathi translations.
6. **Daily Reminders & Alerts:** **EventBridge** daily rule (8:00 PM IST) recalculates projections and sends **Amazon SNS** email warnings in English + Marathi *(avoiding India SMS TRAI DLT delays)*.

---

## AWS Architecture (`ap-south-1` Mumbai)

```text
Mobile PWA (Amplify Hosting)
  ├── PUT resized 1600px JPEG ──▶ Amazon S3 (Presigned URL, private, 30d expiry)
  └── REST/JSON ──▶ API Gateway HTTP API ──▶ Python 3.12 Lambda
                                               ├── Amazon Rekognition DetectText
                                               ├── Amazon Bedrock Vision (glare fallback)
                                               ├── Amazon DynamoDB (Users, Readings, Tariffs)
                                               └── Amazon SNS (Email alerts)

EventBridge Rule (Daily 8:00 PM IST) ──▶ Daily Scheduler Lambda ──▶ DynamoDB + SNS
```

- **Infrastructure as Code:** [meter-mitra-stack.ts](infra/lib/meter-mitra-stack.ts) (AWS CDK)
- **Amplify Hosting Config:** [amplify.yml](amplify.yml)

---

## Run Locally (Zero AWS Credentials Needed)

### 1. Run Test Suite (32 Unit & Integration Tests)
```bash
python3 -m unittest discover -s backend/tests -v
```

### 2. Start Local API + Frontend
```bash
./scripts/dev.sh
```
Open `http://127.0.0.1:5173`. Click **Load Demo** to preview the winter Pune household (`Kulkarni Family (Pune · Winter)`, geyser main load), or use **30-Second Bill Setup** and test the **Clear kWh / Glare (Bedrock) / Wrong Screen** OCR flows.

To run the local frontend against the deployed AWS API:
```bash
./scripts/dev.sh aws
```

---

## Deploy / Update on AWS (`ap-south-1`)

1. Authenticate your AWS CLI session:
   ```bash
   aws login
   ```
2. Deploy the CDK stack (API Gateway, S3, DynamoDB, Lambdas, EventBridge, SNS):
   ```bash
   cd infra
   npm install
   npx cdk deploy
   ```
3. Seed the DynamoDB `Tariffs` table (set `--fac` from your latest `mahadiscom.in` circular):
   ```bash
   TARIFFS_TABLE=<TariffsTableName> USERS_TABLE=<UsersTableName> READINGS_TABLE=<ReadingsTableName> \
   python3 backend/seed_tariffs.py --fac 0.0
   ```
4. Deploy `frontend/` via **AWS Amplify Hosting** using [amplify.yml](amplify.yml) and set environment variable `VITE_API_BASE_URL=<ApiEndpoint>`.

---

## Demo Video Checklist (Under 3 Minutes)
1. **Winter Hook (15s):** Show a Pune winter morning geyser routine and how families only notice the 100-unit slab jump when the bill arrives.
2. **Setup → Snap → Guardrails (60s):** Show 30-second setup, snapping a meter on a `kW`/date screen (rejected), snapping a glare photo (Bedrock fallback recovers digits), and user confirmation.
3. **Forecast & "What to Cut" (45s):** Show the projected units crossing the `100 u slab` marker, ticking **Geyser**, and getting *"Cut geyser use by about 45 min/day"* + estimated rupee savings.
4. **AWS Architecture & Daily Alert (20s):** Show the `ap-south-1` serverless pipeline (Amplify, API Gateway, Lambda, S3, Rekognition, Bedrock, DynamoDB, EventBridge, SNS) and the English + Marathi alert.
