# BuildWise AI — Phase 13A: AWS Deployment Preflight & Cost Validation Report

> **Scope**: Strictly READ-ONLY preflight assessment. **Zero AWS resources were provisioned, modified, or deleted.**  
> **Report Date**: 2026-12-14 | **Preferred Target Region**: `ap-south-1` (Asia Pacific — Mumbai)

---

## 1. AWS Account Inspection Results

| Attribute | Verified Value / Status | Source / Command |
|---|---|---|
| AWS CLI Version | `aws-cli/2.43.4 Python/3.14.10 Windows/11 exe/AMD64` | `aws --version` |
| Account ID | `043282380474` | `aws sts get-caller-identity` |
| Authenticated IAM Identity | `arn:aws:iam::043282380474:user/Orion_User` (`UserId: AIDAQUE6UW25EVEQPY3YD`) | `aws sts get-caller-identity` |
| IAM User Creation Date | `2026-12-04T09:28:18+00:00` | `aws iam get-user --user-name Orion_User` |
| Configured Default Region | `eu-north-1` | `aws configure get region` |
| Accessible Regions | 17 commercial regions including `ap-south-1`, `eu-north-1`, `us-east-1`, etc. | `aws ec2 describe-regions` |
| API Access Verified | EC2 (`describe-*`), S3 (`list-buckets`), IAM (`get-user`, `list-roles`), CloudWatch/Logs (`describe-*`), Budgets (`describe-budgets`), Free Tier (`get-free-tier-usage`) | Direct CLI calls |
| Cost Explorer API | **Inaccessible** (`AccessDeniedException: User not enabled for cost explorer access`) | `aws ce get-cost-and-usage` |

---

## 2. Free Tier and Credit Eligibility

### Verified via AWS CLI
- **Always Free Usage Active**: `aws freetier get-free-tier-usage` succeeded and showed active Always Free allowances for AWS Glue (`20 / 1,000,000` requests), Amazon SQS (`3 / 1,000,000`), CloudWatch (`1 / 1,000,000`), Amazon SNS in `eu-north-1` (`3 / 1,000,000`), and AWS KMS (`4 / 20,000`).
- **EC2 Free Tier Instance Eligibility (`ap-south-1`)**: Verified via `aws ec2 describe-instance-types --region ap-south-1`:
  - `t3.micro` (1 GiB RAM, x86_64): `FreeTier = True`
  - `t3.small` (2 GiB RAM, x86_64): `FreeTier = True`
  - `t4g.small` (2 GiB RAM, arm64): `FreeTier = True`
  - `t3.medium` (4 GiB RAM, x86_64): `FreeTier = False`
  - `t4g.medium` (4 GiB RAM, arm64): `FreeTier = False`
  - `t3.large` (8 GiB RAM, x86_64): `FreeTier = False`
- **Existing AWS Budgets**: `null` (no budgets configured).

### Inaccessible via Current Permissions / Requires Manual Console Confirmation
1. **Root AWS Account Creation Date, Account Plan (Free vs. Paid), & Promotional Credits**: Not exposed by `Orion_User` IAM permissions (`aws ce get-cost-and-usage` returned `AccessDeniedException`). Do **not** assume new-customer credits or 12-month Free Tier eligibility remain active.
2. **Current Month-to-Date Spend**: Cost Explorer is not enabled for this IAM user.

#### Exact AWS Console Navigation for Manual Verification
- **Billing & Credits**: AWS Console -> **Billing and Cost Management** -> **Credits** (check remaining promotional credits & expiry) and **Bills** (check current MTD charges).
- **Free Tier & Plan**: AWS Console -> **Billing and Cost Management** -> **Free Tier** (verify whether 12-month Free Tier / EC2 750-hr allowance applies to this account).
- **Account Creation Date**: AWS Console -> Top-right Account Menu -> **Account** -> **Account Settings**.
- **Cost Explorer Access**: Root user -> **Billing and Cost Management** -> **Cost Explorer** (enable Cost Explorer) and **IAM User and Role Access to Billing Information** (activate if needed).

---

## 3. Existing AWS Resources

| Resource Category | Region | Verified State |
|---|---|---|
| EC2 Instances | `ap-south-1` | `[]` (none) |
| EC2 Instances | `eu-north-1` | `[]` (none) |
| EBS Volumes & Self Snapshots | `ap-south-1` | `[]` (none) |
| Elastic IP Addresses | `ap-south-1` | `[]` (none) |
| Security Groups | `ap-south-1` | `sg-0a3b585707226bed7` (`default` only) |
| S3 Buckets | Global | `["orion-enterprise-ai"]` (existing unrelated bucket; do not touch) |
| IAM Roles | Global | `3` total roles; `0` BuildWise/EC2/SSM roles |
| CloudWatch Log Groups & Alarms | `ap-south-1` | `[]` (none) |
| AWS Budgets | Global | `null` (none) |

---

## 4. Project Deployment Configuration Audit

Audited files: `docker-compose.prod.yml`, `backend/Dockerfile`, `frontend/Dockerfile`, `frontend/nginx.conf`, `.gitignore`, `backend/app/core/config.py`, `backend/app/main.py`, `backend/app/agents/checkpointer.py`, `backend/app/services/quotation_ingestion/storage.py`, `backend/app/mcp_server/server.py`, and `docs/deployment/*`.

### Findings
1. **Missing `.dockerignore` files**: Neither root, `backend/`, nor `frontend/` has a `.dockerignore`. Building `backend/Dockerfile` or `frontend/Dockerfile` without `.dockerignore` sends `.venv/`, `node_modules/`, `dist/`, and caches into the Docker build context, inflating image build time and risking accidental local artifact inclusion.
2. **Backend Worker Memory Multiplier (`backend/Dockerfile`)**: `CMD` runs `uvicorn ... --workers 2`. Because each worker loads `BAAI/bge-small-en-v1.5` (~350–450 MiB RAM each), 2 workers push backend RAM toward ~1.1–1.5 GiB inside the `1536M` Compose limit. Using `--workers 1` is safer on 2–4 GiB EC2 instances.
3. **Alembic Migration Step**: `docker-compose.prod.yml` does not run `alembic upgrade head` automatically on startup; Phase 13B must run `alembic upgrade head` (and Qdrant policy ingestion) explicitly after PostgreSQL/Qdrant become healthy.
4. **S3 Runtime Dependency**: `boto3` is not in `backend/requirements.txt` (verified `boto3: False`). Keep `STORAGE_BACKEND=local` initially on single-EC2 with EBS persistent volume `buildwise_uploads_prod`, or add `boto3` before enabling `STORAGE_BACKEND=s3`.
5. **MCP HTTP Container**: `docker-compose.prod.yml` runs `postgres`, `qdrant`, `backend`, and `frontend`. Remote MCP Streamable HTTP (`app.mcp_server.server --transport streamable-http`) is not yet defined as a Compose service; if exposed later, it must sit behind HTTPS with per-user JWTs (`require_jwt_only=True` in production).
6. **Nginx Reverse Proxy & Health**: `frontend/nginx.conf` proxies `/api/` and `/health` (matching `/health`, `/health/live`, `/health/ready`) to `http://backend:8000` with `client_max_body_size 15m` and security headers. Ports in `docker-compose.prod.yml` bind to `127.0.0.1` by default, ready for a host TLS reverse proxy (Caddy/Nginx).
7. **Startup Independence**: Production startup does **not** depend on dev-only services; `validate_production_settings()` enforces non-placeholder secrets, `DEBUG=false`, `AUTH_COOKIE_SECURE=true`, explicit `CORS_ORIGINS`, and `TRUSTED_HOSTS`.

---

## 5. Architecture Recommendation

**Recommended Phase 13B Architecture (Single EC2 in `ap-south-1`)**:
- **Single EC2 Instance** running Docker Compose (`docker-compose.prod.yml`):
  - Host TLS Reverse Proxy (**Caddy** with automatic Let's Encrypt on `:443`, or Nginx + Certbot) forwarding to `127.0.0.1:8080`.
  - `frontend` (`nginx-unprivileged` serving Vite SPA and proxying `/api/` + `/health*` to `backend:8000`).
  - `backend` (FastAPI + LangGraph + `BAAI/bge-small-en-v1.5` CPU embeddings, `--workers 1`).
  - `postgres` (PostgreSQL 16 on persistent EBS volume `buildwise_pgdata_prod`).
  - `qdrant` (Qdrant on persistent EBS volume `buildwise_qdrant_data_prod`).
  - **Local EBS storage initially** (`STORAGE_BACKEND=local`, backed by `buildwise_uploads_prod` & `buildwise_staging_prod`).
- **Explicitly Avoided Initially**: RDS, ECS/EKS, NAT Gateway, Application Load Balancer, Amazon Bedrock, and ElastiCache.
- **Optional Later**: S3 document storage (`boto3` + scoped IAM role), CloudWatch Logs agent (14-day retention), and separate MCP HTTP service behind HTTPS.

---

## 6. EC2 Instance Comparison (`ap-south-1`, Linux On-Demand)

| Instance Type | vCPU | RAM | Arch | Free Tier Eligible (`ap-south-1`) | On-Demand Rate (USD/hr) | Suitability for BuildWise AI Stack |
|---|---:|---:|---|---|---:|---|
| `t3.micro` | 2 | 1 GiB | x86_64 | **Yes** | ~$0.0104 | **Not suitable** — OOM risk running Postgres + Qdrant + PyTorch embeddings together |
| `t3.small` | 2 | 2 GiB | x86_64 | **Yes** | **$0.0208** | **Tight / Minimum practical** — requires `--workers 1` and 2 GiB swap file; minimal headroom during PDF extraction + embedding |
| `t4g.medium` | 2 | 4 GiB | arm64 | No | **$0.0224** | **Best cost/performance** if building ARM64 images (half the price of `t3.medium`, 4 GiB RAM) |
| `t3.medium` | 2 | 4 GiB | x86_64 | No | **$0.0416** | **Recommended x86_64 option** — comfortable 4 GiB RAM for Postgres + Qdrant + FastAPI + embeddings with zero arch changes |
| `t3.large` | 2 | 8 GiB | x86_64 | No | **$0.0832** | **Comfortable / High headroom** — ideal if scaling to `--workers 2+` or concurrent users |

*Note: `t3.*` and `t4g.*` are burstable instances; if CPU credits are exhausted under sustained load, Unlimited mode charges ~$0.05/vCPU-hour. Keep CPU credits in Standard mode or monitor `CPUCreditBalance`.*

---

## 7. Monthly Cost Breakdown (USD and INR)

Assumptions: 730 hours/month, `ap-south-1` Linux On-Demand rates, 30 GB `gp3` EBS (~$0.088/GB-mo = $2.64), 1 Public IPv4 ($0.005/hr = $3.65/mo), 10 GB outbound transfer (~$1.09/mo), 15 GB EBS snapshots (~$0.75/mo), optional CloudWatch Logs 2 GB @ 14-day retention (~$1.20/mo), optional S3 5 GB (~$0.15/mo), illustrative FX **1 USD = ₹85 INR** (actual bills depend on usage, GST, and FX rate).

| Cost Component | Option 1: Lowest-Cost (`t3.small`, 2 GiB) | Option 2: Recommended (`t3.medium`, 4 GiB) | Option 3: Comfortable (`t3.large`, 8 GiB) |
|---|---:|---:|---:|
| EC2 Compute (730 hrs) | $15.18 (₹1,290) | $30.37 (₹2,581) | $60.74 (₹5,163) |
| EBS `gp3` (30 GB) | $2.64 (₹224) | $2.64 (₹224) | $2.64 (₹224) |
| Public IPv4 (1 attached IP) | $3.65 (₹310) | $3.65 (₹310) | $3.65 (₹310) |
| Outbound Data Transfer (10 GB) | $1.09 (₹93) | $1.09 (₹93) | $1.09 (₹93) |
| EBS Snapshots (15 GB) | $0.75 (₹64) | $0.75 (₹64) | $0.75 (₹64) |
| CloudWatch Logs (optional, 14d retention) | $1.20 (₹102) | $1.20 (₹102) | $1.20 (₹102) |
| Optional S3 (5 GB, later phase) | $0.15 (₹13) | $0.15 (₹13) | $0.15 (₹13) |
| **Standard On-Demand Total (USD / INR)** | **~$24.66 / ₹2,096** | **~$39.85 / ₹3,387** | **~$70.22 / ₹5,969** |
| **If 12-mo Free Tier Applies (`t3.small` + 30GB EBS + 1 IPv4)** | **~$3.19 / ₹271** (until credits/tier expire) | **~$39.85 / ₹3,387** (`t3.medium` not Free Tier) | **~$70.22 / ₹5,969** (`t3.large` not Free Tier) |
| **Estimated Cost After Credits Expire** | **~$24.66 / ₹2,096** | **~$39.85 / ₹3,387** | **~$70.22 / ₹5,969** |

*Note on Domain & TLS*: Let's Encrypt TLS via Caddy/Certbot is **$0**. A custom domain (if not already owned) adds ~$10–$15/year (~$1/mo). Alternatively, `t4g.medium` (4 GiB ARM64) reduces Option 2 compute from $30.37 to **$16.35/mo** (total ~$25.83 / ₹2,196/mo).

### Recommended Manual AWS Budget
- Set a monthly **AWS Budget** at **$10 USD** (if testing Free-Tier `t3.small`) or **$45 USD** (for `t3.medium`) with email alerts at **50%**, **80%**, and **100%** actual + forecasted spend.

---

## 8. Security Assessment

1. **SSH Access**: Restrict TCP `22` strictly to the operator's static `/32` IP (or use AWS Systems Manager Session Manager with an EC2 IAM instance profile so port `22` stays completely closed).
2. **Security Group Ingress**: Allow only `80/tcp` (ACME HTTP-01 challenge redirect) and `443/tcp` (HTTPS) publicly. **Never** open `5432` (PostgreSQL), `6333`/`6334` (Qdrant), or `8000` (raw FastAPI) to `0.0.0.0/0`.
3. **HTTPS Termination & Cookies**: Terminate TLS on EC2 (Caddy/Nginx) and keep `AUTH_COOKIE_SECURE=true`, `AUTH_COOKIE_SAMESITE=lax`, explicit `CORS_ORIGINS`, and explicit `TRUSTED_HOSTS`.
4. **Secrets & Env**: Store `.env.prod` only on the EC2 host (`chmod 600`), never in Git. Generate fresh 32+ char `AUTH_JWT_SECRET`, 16+ char `POLICY_INGEST_API_KEY`, and strong `POSTGRES_PASSWORD`. Disable `ALLOW_ADMIN_BOOTSTRAP` immediately after creating the initial admin.
5. **MCP Authentication**: Keep remote Streamable HTTP MCP in `require_jwt_only=True` production mode behind HTTPS; never enable shared-token bypass.
6. **S3 IAM Least Privilege (when enabled)**: Attach an EC2 IAM Role scoped strictly to `s3:PutObject`, `s3:GetObject`, `s3:DeleteObject`, and `s3:HeadObject` on `arn:aws:s3:::<bucket>/<prefix>/*` with `AES256` SSE.
7. **Containers, Logs & OS**: Keep non-root container users (`buildwise` `uid=10001`, `nginx-unprivileged`), `RedactingJsonFormatter` log redaction, automated daily `pg_dump` + Qdrant snapshots, and unattended OS security updates.

---

## 9. Git & Deployment Readiness

- **Current Branch**: `main`
- **Latest Commit**: `fbd2a07` (*Phase 10: end-to-end validation, dashboard summary API, Playwright QA, and demo package*)
- **Working Tree Status**: **Dirty** — Phases 11, 12, and 12.1 changes (auth/RBAC, PostgreSQL checkpointer, storage abstraction, Dockerfiles, `docker-compose.prod.yml`, `docs/deployment/`, updated tests, and screenshots) are currently **uncommitted**.
- **Ignored Files Verified**: `.env`, `.env.*` (except `.env.example`), `.venv/`, `backend/storage/`, `frontend/node_modules/`, `frontend/dist/`, and `frontend/test-results/` are properly ignored by `.gitignore`.
- **Recommendation**: Create a clean Git checkpoint commit (e.g., `Phase 11-12.1: auth, RBAC, production readiness, and deployment prep`) before Phase 13B deployment.

---

## 10. Deployment Blockers

1. **Missing `.dockerignore` files** (root, `backend/`, `frontend/`) — causes `.venv/` and `node_modules/` to enter Docker build contexts.
2. **Backend Uvicorn worker count (`--workers 2`)** in `backend/Dockerfile` — risks memory pressure on 2–4 GiB EC2 due to duplicate SentenceTransformers model loads.
3. **Uncommitted Phase 11–12.1 changes** — deployment from Git would miss auth, RBAC, and production Docker configs until committed.
4. **AWS Billing / Free Tier / Cost Explorer Verification** — IAM user `Orion_User` lacks Cost Explorer access, and no AWS Budgets exist yet.
5. **Live S3 Integration (only if `STORAGE_BACKEND=s3` is chosen)** — `boto3` is not yet in `backend/requirements.txt` and S3 was only mock-tested (resolved if starting with `STORAGE_BACKEND=local` on EBS).

---

## 11. Exact Manual Actions Required From the User

1. **Verify Account Billing & Credits in AWS Console** (see Section 2 navigation steps): confirm whether 12-month Free Tier or promotional credits apply, and enable **Cost Explorer**.
2. **Create an AWS Monthly Budget** (e.g., $10 or $45 USD) with 50% / 80% / 100% email alerts.
3. **Approve Target EC2 Instance Size**: choose `t3.medium` (recommended 4 GiB x86_64, ~$39.85/mo), `t4g.medium` (4 GiB ARM64, ~$25.83/mo), or `t3.small` (2 GiB Free-Tier-eligible with swap, ~$24.66/mo on-demand / ~$3.19/mo if Free Tier covers EC2+EBS+IPv4).
4. **Provide Deployment Preferences**: confirm whether to deploy with an IP/nip.io or a custom domain for HTTPS, and approve creating a Phase 11–12.1 Git checkpoint commit + `.dockerignore` / `--workers 1` fix before provisioning.

---

## 12. Go / No-Go Recommendation

### Classification: **READY AFTER MANUAL CONFIRMATION**

The BuildWise AI codebase, authentication/RBAC, PostgreSQL checkpointer, Qdrant RAG, MCP security, and production Docker architecture are verified and pass all automated tests (79 backend pytest, 10 frontend Vitest, Playwright authenticated E2E). Deployment should proceed to Phase 13B **after** you confirm the EC2 instance choice, verify Free Tier/billing status and set an AWS Budget in the Console, and approve adding `.dockerignore` + committing the Phase 11–12.1 checkpoint.
