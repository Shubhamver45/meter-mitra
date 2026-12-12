# Meter Mitra — Catch MSEDCL Slabs Before the Bill

**Meter Mitra** helps Maharashtra households avoid electricity bill shocks by turning periodic phone photos of their digital electricity meter into:
1. **Verified kWh readings** (Amazon Rekognition `DetectText` + Amazon Bedrock Vision fallback for glare/angle + cycling-screen rejection + manual edit & sanity checks).
2. **Honest recency-weighted cycle forecasts** (`recent units/day × days left + units used`).
3. **MSEDCL LT-I(B) telescopic & pro-rata bill estimates** loaded from DynamoDB (never hardcoded).
4. **Plain-language "What to Cut" actions** (e.g., *"Cut AC use by about 45 min/day"* + Marathi alert text) and daily **EventBridge Scheduler → SNS Email** warnings.

---

## Architecture (`ap-south-1` Mumbai)

- **Frontend (PWA):** React + Vite + TypeScript hosted on **AWS Amplify Hosting** (`frontend/`)
- **API & Compute:** **API Gateway HTTP API + Python 3.12 Lambdas** (`backend/lambdas/`)
- **Photo Storage:** Private **Amazon S3** bucket with short-lived presigned `PUT` URLs
- **Meter OCR:** **Amazon Rekognition `DetectText`** first pass; **Amazon Bedrock Converse API** (Claude Vision) fallback when confidence `< 92%` or screen label is ambiguous
- **Database:** **Amazon DynamoDB** (`Users`, `Readings`, `Tariffs`)
- **Daily Reminders & Slab Alerts:** **EventBridge Scheduler** (daily 8:00 PM IST) → Lambda → **Amazon SNS (Email)** *(India SMS requires TRAI DLT registration, so Email + Web Push are used for the hackathon)*
- **Infrastructure as Code:** **AWS CDK** (`infra/`)

---

## Run Locally (Zero AWS Credentials Needed)

### 1. Run Backend Unit & Integration Tests
```bash
python3 -m unittest discover -s backend/tests -v
```

### 2. Start Local API Server (with local JSON store & OCR simulation modes)
```bash
python3 backend/local_server.py
```
This seeds the MSEDCL LT-I(B) tariff schedule into `backend/local_data.json` and listens on `http://127.0.0.1:8000`.

### 3. Start Frontend PWA
```bash
cd frontend
npm install
npm run dev
```
Open `http://127.0.0.1:5173`. Use **Load Demo** in the top bar for a pre-seeded 12-day Pune household approaching the 100-unit slab, or complete the **30-Second Bill Setup** and test the **Clear kWh / Glare (Bedrock) / Wrong Screen** OCR scenarios.

---

## Deploy to AWS (`ap-south-1`)

1. Install AWS CLI and configure credentials for `ap-south-1`.
2. Enable Bedrock model access (e.g., Anthropic Claude 3.5 Sonnet cross-region inference profile) in your AWS account.
3. Deploy the CDK stack:
   ```bash
   cd infra
   npm install
   npx cdk bootstrap
   npx cdk deploy
   ```
4. Seed the DynamoDB `Tariffs` table (set `--fac` if applicable from the latest `mahadiscom.in` circular):
   ```bash
   TARIFFS_TABLE=<TariffsTableName> USERS_TABLE=<UsersTableName> READINGS_TABLE=<ReadingsTableName> \
   python3 backend/seed_tariffs.py --fac 0.0
   ```
5. Build/host `frontend/` on **AWS Amplify Hosting** with `VITE_API_BASE_URL=<ApiEndpoint>`.
