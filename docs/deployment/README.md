# BuildWise AI — Production Deployment Guide

This directory contains the production readiness, infrastructure assessment, and deployment preparation documentation for **BuildWise AI** (Phase 12). No AWS resources have been provisioned.

## Architecture Overview

```
                    +-----------------------------+
                    |  TLS Reverse Proxy (Caddy / |
                    |  Nginx on EC2, Port 443)    |
                    +--------------+--------------+
                                   |
            +----------------------+----------------------+
            | Static SPA (/)                              | /api/* & /health*
            v                                             v
+-----------------------+                    +------------------------+
| Frontend Container    |                    | FastAPI Backend        |
| (nginx-unprivileged)  |                    | (uvicorn, non-root)    |
+-----------------------+                    +--+--------+---------+--+
                                                |        |         |
                       +------------------------+        |         +-------------------+
                       |                                 |                             |
                       v                                 v                             v
            +--------------------+            +--------------------+        +--------------------+
            | PostgreSQL 16      |            | Qdrant Vector DB   |        | Document Storage   |
            | - 22 ORM tables    |            | - 384-dim cosine   |        | - Local (dev)      |
            | - Auth/RBAC        |            | - Policy chunks    |        | - S3 (production)  |
            | - Rate limits      |            +--------------------+        +--------------------+
            | - LangGraph ckpts  |
            +--------------------+
```

## Document Index

1. [Environment & Secrets Reference](file:///b:/BuildWise%20AI/docs/deployment/environment_and_secrets.md) — Configuration separation, startup validation, HTTPS, CORS, and CSRF/cookie rules.
2. [Docker Production Setup](file:///b:/BuildWise%20AI/docs/deployment/docker_production.md) — Non-root containers, resource limits, health probes, and `docker-compose.prod.yml`.
3. [Database, Checkpointer & Qdrant Operations](file:///b:/BuildWise%20AI/docs/deployment/database_and_qdrant.md) — Alembic migrations, backup/restore, LangGraph checkpoint retention, Qdrant snapshots, and `BAAI/bge-small-en-v1.5` RAM/caching.
4. [Storage & MCP Security](file:///b:/BuildWise%20AI/docs/deployment/storage_and_mcp_security.md) — S3 storage abstraction, upload confinement, and MCP STDIO / Streamable HTTP security boundaries.
5. [AWS Cost & Infrastructure Assessment](file:///b:/BuildWise%20AI/docs/deployment/aws_cost_assessment.md) — Cost-conscious single-EC2 + S3 + CloudWatch design, Free Tier caveats, billing alerts, and cleanup.
6. [Operations Checklist & Rollback Plan](file:///b:/BuildWise%20AI/docs/deployment/operations_checklist.md) — Pre-flight checklist, rollback steps, and operational troubleshooting.
