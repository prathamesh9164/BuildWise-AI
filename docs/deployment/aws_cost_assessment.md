# AWS Cost-Conscious Infrastructure Assessment

> **Status**: Planning & cost assessment only. **Zero AWS resources have been provisioned.**

## Recommended Single-Node Architecture (Cost-Minimized)

To avoid expensive managed services (**no RDS, ECS/EKS, NAT Gateway, ALB, Bedrock, or ElastiCache**), run the Docker Compose production stack on a single EC2 instance in `ap-south-1` (Mumbai), paired with S3 for quotation documents/backups and CloudWatch Logs with strict retention.

### RAM & Instance Sizing Assessment

| Component | Expected Working RAM | Compose Limit |
|---|---:|---:|
| PostgreSQL 16 | 150–300 MB | 512 MB |
| Qdrant (`procurement_policies`) | 120–250 MB | 512 MB |
| FastAPI + `BAAI/bge-small-en-v1.5` (CPU) | 600–1,100 MB | 1,536 MB |
| Frontend Nginx + OS + Caddy TLS | 150–250 MB | 128 MB + host |
| **Total** | **~1.0–1.9 GB** | **~2.7 GB** |

- **`t3.micro` (1 GB RAM)** and **`t3.small` (2 GB RAM)** are **insufficient** for running PostgreSQL + Qdrant + PyTorch/SentenceTransformers simultaneously without OOM risk.
- **Minimum viable single-node**: **`t3.medium` (2 vCPU, 4 GB RAM)** with a 2 GB swap file as safety buffer.
- **Staged alternative**: If staying on a Free-Tier-eligible `t2.micro`/`t3.micro`, split PostgreSQL/Qdrant or move embeddings to a separate worker — otherwise use `t3.medium`.

## Estimated Monthly Cost (`ap-south-1`, Illustrative USD)

| Resource | Specification | Est. Monthly Cost (USD) | Notes |
|---|---|---:|---|
| EC2 `t3.medium` (On-Demand, 730 hrs) | 2 vCPU, 4 GB RAM | ~$30.66 | ~\$0.042/hr in `ap-south-1` |
| EBS `gp3` Root + Data Volume | 30 GB, 3000 IOPS | ~$2.64 | ~\$0.088/GB-month |
| Public IPv4 Address | 1 attached IPv4 | ~$3.65 | \$0.005/hr since Feb 2024 |
| Amazon S3 (Quotation docs + PG backups) | 5 GB Standard + <10k reqs | ~$0.15 | Enable lifecycle to Glacier/expire old backups |
| CloudWatch Logs | 2 GB ingestion, 14-day retention | ~$1.20 | Never leave retention as "Never Expire" |
| Outbound Data Transfer | 10 GB/month | ~$1.09 | First 100 GB internet egress ~\$0.109/GB |
| **Estimated Total** | | **~$39.39 / month** | Verify exact prices in AWS Pricing Calculator |

## Free Tier Assumptions & Billing Risks

1. **Free Tier Eligibility**: AWS Free Tier terms depend on account age (12-month vs. Always Free) and regional/account-specific offers. `t3.medium` is **not** Free-Tier-eligible; Public IPv4 (\$0.005/hr) is **billable** when attached to an EC2 instance beyond Free Tier allowances.
2. **Billing Risks**:
   - Leaving CloudWatch Logs retention unlimited.
   - Unbounded EBS snapshots or uncleaned S3 backup versions.
   - High LLM API usage (Groq/OpenAI) if unbounded retries occur.
   - Accidental creation of NAT Gateways (~\$32/mo + data) or ALBs (~\$18/mo).

## Budget & Billing Alerts (Mandatory Before Launch)

1. Create an **AWS Budgets** zero-spend or \$10 / \$25 / \$45 monthly cost budget with email alerts at 50%, 80%, and 100%.
2. Enable **AWS Cost Anomaly Detection**.
3. Tag all resources with `Project=BuildWiseAI`, `Environment=prod`, `ManagedBy=manual-iac`.

## Resource Cleanup Guide

When tearing down an environment:
1. `docker compose -f docker-compose.prod.yml down -v` (after exporting final DB/Qdrant backups if needed).
2. Empty and delete the S3 bucket.
3. Terminate the EC2 instance and verify the attached EBS volume and Elastic/Public IPv4 are released.
4. Delete CloudWatch Log Groups and EBS snapshots.
5. Confirm zero active resources in AWS Cost Explorer / EC2 Global View.
