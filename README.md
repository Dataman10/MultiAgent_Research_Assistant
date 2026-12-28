# Autonomous Research Agent

A multi-agent service that turns a topic into a written report. It drafts with a LangGraph pipeline, reviews its own work, screens input and output with AWS Bedrock Guardrails, remembers past reports, and runs on AWS ECS Fargate.

> **Scope:** the agents write from the language model's own knowledge. They do not browse the web, so verify facts before relying on a report.

## Contents

- [Features](#features)
- [Architecture](#architecture)
- [Project structure](#project-structure)
- [Local development](#local-development)
- [Deployment](#deployment)
- [Configuration](#configuration)
- [API reference](#api-reference)
- [Operations](#operations)
- [Security](#security)
- [Troubleshooting](#troubleshooting)
- [Known limitations](#known-limitations)

## Features

| Area           | Implementation                                                                                  |
| -------------- | ----------------------------------------------------------------------------------------------- |
| Agent pipeline | LangGraph: Research → Summarize → Write → Verify, with a critic-driven rewrite loop             |
| LLM gateway    | TensorZero 2026.6.0: Gemini `gemini-3.1-flash-lite`, falling back to Groq `openai/gpt-oss-120b` |
| Safety         | Bedrock Guardrails on input and output; detected PII is masked or blocked according to policy   |
| Memory         | Redis semantic cache and session history; PostgreSQL + pgvector long-term memory                |
| Evaluation     | Four LLM-as-judge scores per report, traced in LangSmith                                        |
| Red teaming    | PyRIT 0.14.0: jailbreak, XPIA, crescendo and skeleton key attacks                               |
| Web UI         | 3D pipeline view (Three.js) driven by live job progress                                         |
| Delivery       | Terraform for infrastructure; GitHub Actions for test, build and deploy                         |

## Architecture

```mermaid
flowchart LR
    U[Browser / API client] --> ALB[Application Load Balancer]
    ALB --> API
    subgraph Task[ECS Fargate task]
        API[FastAPI]
        W[Worker + LangGraph]
        TZ[TensorZero sidecar]
    end
    API -->|enqueue| R[(Redis)]
    R -->|consume| W
    W --> TZ
    TZ --> G[Gemini]
    TZ -.fallback.-> Q[Groq]
    API --> BG[Bedrock Guardrails]
    W --> BG
    W --> DB[(PostgreSQL + pgvector)]
    W --> LS[LangSmith]
```

**Request lifecycle**

1. `POST /research` screens the topic and adds a job to a Redis stream.
2. A worker checks the cache and long-term memory for a recent match.
3. Otherwise the agents research, summarize, write and verify the report.
4. The report passes the output guardrail, is stored, and is evaluated.
5. The client polls `GET /result/{job_id}` for progress and the final report.

## Project structure

```
.
├── backend/              FastAPI application
│   ├── app/
│   │   ├── api/            routes and request schemas
│   │   ├── agents/         LangGraph pipeline
│   │   ├── core/           configuration, auth, database pool
│   │   ├── llm/            gateway client, retry, embeddings
│   │   ├── services/       guardrails, evaluation, PDF/JSON output
│   │   ├── storage/        memory, cache, job queue
│   │   ├── main.py         application entry point
│   │   └── worker.py       job processing
│   ├── Dockerfile
│   └── requirements.txt
├── frontend/             web UI
├── gateway/              TensorZero configuration and prompt templates
├── redteam/              PyRIT dashboard
├── infra/
│   ├── terraform/          AWS resources
│   └── scripts/            state bootstrap and UI preview
├── tests/                pytest suite
└── .github/workflows/    CI/CD pipeline
```

## Local development

Requires Python 3.12.

```bash
pip install -r tests/requirements.txt
python -m pytest
```

The tests fake Redis and mock AWS, the database and the LLMs. They need no credentials and do not replace an end-to-end check on a deployed stack.

To preview the UI with simulated data:

```bash
python infra/scripts/preview.py
# open http://localhost:8000/?demo
```

## Deployment

### Prerequisites

- An AWS account and [AWS CLI](https://aws.amazon.com/cli/), configured with `aws configure` (region `ap-south-1`)
- [Terraform](https://developer.hashicorp.com/terraform/install) and [Git](https://git-scm.com/downloads)
- API keys: [Gemini](https://aistudio.google.com/apikey), [Groq](https://console.groq.com/keys) and optionally [LangSmith](https://smith.langchain.com)

Docker is not needed locally; GitHub Actions builds the images.

### 1. Create the Terraform state backend (once)

```bat
infra\scripts\bootstrap.bat
```

On macOS, Linux or Git Bash, run `./infra/scripts/bootstrap.sh`. S3 bucket names are globally unique. If `research-agent-tfstate-aps1` is taken, rename it in the script and in `infra/terraform/providers.tf`.

### 2. Set secrets

Set these in the shell that will run Terraform, on **every** apply. Omitting one overwrites the stored value with its default.

| Variable                   | Required                                               |
| -------------------------- | ------------------------------------------------------ |
| `TF_VAR_gemini_api_key`    | Yes                                                    |
| `TF_VAR_groq_api_key`      | Yes                                                    |
| `TF_VAR_api_key`           | Strongly recommended; authentication is off without it |
| `TF_VAR_langsmith_api_key` | Optional                                               |

Use `set NAME=value` in Windows CMD (no quotes) or `export NAME=value` in Bash. Never commit keys.

### 3. Provision infrastructure

```bash
cd infra/terraform
terraform init
terraform apply -var-file=trial.tfvars
```

Note the `alb_dns` output.

`trial.tfvars` is the low-cost profile. For the full profile (larger task, autoscaling to 5, VPC endpoints, always-on PyRIT dashboard, 7-day backups):

```bash
terraform apply -var="app_image=placeholder" -var="pyrit_image=placeholder" \
  -var='pyrit_allowed_cidrs=["<your-ip>/32"]'
```

| Setting                   | Trial                | Full                 |
| ------------------------- | -------------------- | -------------------- |
| App task                  | 1 vCPU / 3 GB, max 1 | 2 vCPU / 4 GB, max 5 |
| PyRIT dashboard           | Off                  | On                   |
| Interface VPC endpoints   | Off                  | On                   |
| Database backups          | 1 day                | 7 days               |
| Final snapshot on destroy | **No**               | Yes                  |
| Rough monthly cost        | ~$100–110            | ~$250                |

Costs are estimates, not quotes. Check AWS Billing for actual usage. AWS Free plan accounts restrict some settings, including backup retention.

### 4. Configure CI/CD

In the GitHub repository, open **Settings → Secrets and variables → Actions** and add `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY`. Use a dedicated IAM user rather than the root account.

```bash
git push -u origin main
```

Each push to `main` runs the tests, builds three images, pushes them to ECR, updates ECS and waits for the services to stabilise, attempting a rollback on failure. Infrastructure changes are **not** applied by CI; run Terraform for those.

### 5. Verify

```bash
curl http://<alb_dns>/health
```

A healthy response is `{"status":"ok","redis":"ok"}`. Then open `http://<alb_dns>/`, save your API key and submit a topic. `/health` does not test the database or the LLM providers, so always submit one real job.

## Configuration

Terraform writes runtime settings to the `research-agent/config` secret. Change them in `infra/terraform/secrets.tf`, apply, then restart the ECS service.

| Setting                                     | Default   | Purpose                            |
| ------------------------------------------- | --------- | ---------------------------------- |
| `AGENT_MAX_ITERATIONS`                      | 2         | Maximum drafts per report          |
| `WORKER_CONCURRENCY`                        | 5         | Parallel jobs per task             |
| `CACHE_TTL`                                 | 3600 s    | Semantic cache lifetime            |
| `CACHE_SIMILARITY_THRESHOLD`                | 0.85      | Minimum similarity for a cache hit |
| `RESULT_TTL`                                | 3600 s    | How long results can be fetched    |
| `RATE_LIMIT_REQUESTS` / `RATE_LIMIT_WINDOW` | 10 / 60 s | Submission rate limit              |

Models are set in `gateway/tensorzero.toml`; prompts are in `gateway/templates/`.

The `APP_ROLE` environment variable (`all`, `api` or `worker`) lets the API and workers be split into separate services. The provided Terraform runs `all`.

## API reference

Send `X-API-Key` on every endpoint except `/`, `/static/*` and `/health`.

| Method and path             | Description                         |
| --------------------------- | ----------------------------------- |
| `POST /research`            | Submit a job                        |
| `GET /result/{job_id}`      | Progress or final report            |
| `GET /result/{job_id}/pdf`  | Report as PDF                       |
| `GET /session/{session_id}` | Session history                     |
| `GET /diff/{topic}`         | Changes against the previous report |
| `GET /evaluate/{job_id}`    | Run evaluation for a finished job   |
| `POST /run-evaluation`      | Batch evaluation, up to 10 topics   |
| `GET /stats`                | Queue and Redis statistics          |
| `GET /health`               | Health check                        |

```bash
curl -X POST http://<alb_dns>/research \
  -H "Content-Type: application/json" \
  -H "X-API-Key: <key>" \
  -d '{"topic": "Small language models on edge devices", "output_format": "text"}'
# {"job_id": "...", "session_id": "..."}
```

`output_format` is `text`, `pdf` or `json`. Topics are limited to 2000 characters.

## Operations

**Logs:** CloudWatch log groups `/ecs/research-agent-app`, `/ecs/research-agent-tensorzero` and `/ecs/research-agent-pyrit`.

**Scaling:** the app service scales on CPU and on the `WorkerUtilization` metric, up to `app_max_capacity`.

**Red team:** a one-off task runs every Monday at 02:00 UTC, including in the trial profile. With the dashboard enabled, open `http://<alb_dns>:8001/`. An `ERROR` result means the request failed and says nothing about the guardrail.

**Tear down**

```bash
cd infra/terraform
terraform destroy -var-file=trial.tfvars
```

> **Warning:** with the trial profile this permanently deletes the database without a final snapshot.

For the full profile, pass the same `-var` flags used to apply. It keeps a final snapshot, which must be renamed or deleted before a later destroy, and the deleted secret blocks re-creation for 30 days unless force-deleted. The Terraform state bucket and lock table are not removed.

## Security

- Set `TF_VAR_api_key`. Without it, anyone with the URL can use your LLM quota.
- Traffic is **HTTP** by default. Set `acm_certificate_arn` to enable HTTPS before handling real data.
- The PyRIT dashboard has no login. Restrict `pyrit_allowed_cidrs` to your own IP.
- Secrets live in AWS Secrets Manager. Terraform state also contains them, so keep the state bucket private.
- Free LLM tiers may use prompts and responses to improve their products. Do not send confidential data.
- Rotate any key that has been pasted into a chat, log or commit.

## Troubleshooting

| Symptom                              | Likely cause and fix                                          |
| ------------------------------------ | ------------------------------------------------------------- |
| `FreeTierRestrictionError` on RDS    | Use `-var-file=trial.tfvars`                                  |
| Terraform asks for `var.app_image`   | Use the var file, or pass `placeholder`                       |
| Site returns 503 after apply         | Images are not deployed yet; run the GitHub Actions workflow  |
| `401 Invalid or missing API key`     | Save the value of `TF_VAR_api_key` in the UI                  |
| Jobs fail with an internal error     | Check the TensorZero logs for invalid keys or exhausted quota |
| App task restarts with out-of-memory | Raise `app_memory`                                            |

## Known limitations

- No live web search or source citations.
- PDF export cannot render Devanagari text or the ₹ symbol.
- The rate limit sees the load balancer's address, so clients effectively share it.
- A single Redis node and single-AZ database: no high availability.
- TensorZero is archived; 2026.6.0 is its final release, so plan a replacement gateway.
