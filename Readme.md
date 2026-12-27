# Cloud Cost Optimizer

**An evidence-driven platform for optimizing cloud infrastructure and AI usage costs.**

Cloud Cost Optimizer analyzes AWS billing data, infrastructure telemetry, and AI usage logs to identify cost-saving opportunities while considering workload requirements and performance risks.

Instead of simply identifying expensive resources, it evaluates **what can be optimized, why it should be optimized, and how much could potentially be saved.**

## 1. Problem Statement

Traditional cloud cost monitoring focuses mainly on expenditure: how much an organization spends and which services cost the most.

However, high expenditure does not necessarily mean inefficiency.

- An expensive EC2 instance might be heavily utilized.
- An instance with consistently low utilization might be overprovisioned.
- Non-production resources might run unnecessarily outside working hours.
- AI applications might use expensive models for relatively simple tasks.
- Repeated prompts, excessive tokens, and unnecessary retries can increase inference costs.

**The challenge is to identify genuine optimization opportunities without compromising application performance or output quality.**

## 2. What the Project Solves

The platform focuses on two major optimization areas.

### Infrastructure Cost Optimization

- **EC2 rightsizing:** Identify potentially overprovisioned instances using CPU and memory utilization.
- **Memory optimization:** Identify workloads that may benefit from a different instance configuration.
- **Resource scheduling:** Find non-production resources that may not need to run continuously.
- **Performance-aware decisions:** Evaluate latency, errors, and telemetry coverage before recommending changes.

### AI Usage Cost Optimization

- **Model selection:** Identify opportunities to use appropriately capable, lower-cost models.
- **Token optimization:** Detect unnecessarily large prompts, context, and outputs.
- **Caching opportunities:** Analyze repeated prompts and shared prefixes using hashes.
- **Retry analysis:** Identify potentially inefficient repeated requests.
- **Cost analysis:** Calculate estimated inference expenditure using token consumption and model pricing.

**The goal is not to choose the cheapest option, but to find the most cost-efficient option that meets workload requirements.**

## 3. System Architecture

```mermaid
flowchart TD
    A[AWS CUR] --> D[Data Ingestion]
    B[Infrastructure Telemetry] --> D
    C[AI Usage Logs] --> D

    D --> E[Validation and Integration]
    E --> F[PySpark Processing]

    F --> G[Infrastructure Analyzer]
    F --> H[AI Cost Analyzer]

    G --> I[Infrastructure Rules]
    H --> J[AI Optimization Analyzer]

    I --> K[Savings Estimation]
    J --> K

    K --> L[Confidence Evaluation]
    L --> M[Recommendation Engine]
    M --> N[Ranking Engine]

    N --> O[PostgreSQL]
    O --> P[FastAPI]
    P --> Q[React Dashboard]
```

**Processing flow:** Ingestion → Validation → Integration → Analysis → Savings Estimation → Confidence Evaluation → Recommendation Generation → Ranking → Storage → Dashboard.

## 4. Data Sources

The platform combines three datasets to understand both expenditure and workload behavior.

| Dataset | Purpose |
|---|---|
| **AWS CUR** | Actual recorded infrastructure usage and costs. |
| **Infrastructure Telemetry** | CPU, memory, latency, and error measurements. |
| **AI Usage Logs** | Model usage, token consumption, request types, latency, retries, and prompt-related patterns. |

**Key decision:** Cost data alone is insufficient for optimization. Billing information must be evaluated alongside operational and usage data.

## 5. Infrastructure Optimization Logic

Infrastructure recommendations use rule-based analysis.

### R1 — EC2 Rightsizing

Identifies potentially overprovisioned instances.

| Current instance | Proposed instance |
|---|---|
| `m5.2xlarge` | `m5.xlarge` |
| `m5.xlarge` | `m5.large` |

The rule evaluates CPU p95, memory p95, performance thresholds, instance compatibility, and potential price differences.

**Important decision:** Using p95 utilization instead of averages helps account for periods of higher resource consumption.

### R2 — Memory Optimization

Evaluates whether an `m5.xlarge` workload with high memory utilization and relatively low CPU utilization could benefit from an `r5.large` instance.

The recommendation requires reviewing memory headroom and workload compatibility.

### R3 — Non-Production Scheduling

Identifies non-production EC2 resources that may not need continuous operation.

The current analysis checks:

- Off-hours CPU utilization below 5%.
- Memory utilization no greater than 70%.
- Acceptable latency and error counts.
- At least three observed days per usable time slot.
- At least 80% off-hours telemetry coverage.

The proposed schedule is weekdays, 09:00–19:00 UTC.

**Important decision:** Scheduling recommendations require historical evidence rather than relying on a single low-utilization measurement.

## 6. AI Usage Optimization Logic

AI optimization follows a separate analysis approach because inference costs depend on model selection, token consumption, and request behavior.

| Optimization area | Analysis |
|---|---|
| **Model routing** | Match model capability to task complexity. |
| **Prompt efficiency** | Identify unnecessary input and context tokens. |
| **Output optimization** | Investigate excessive response generation. |
| **Caching** | Analyze repeated prompts and shared prefixes. |
| **Retry analysis** | Identify potentially unnecessary repeated requests. |
| **Inference cost** | Estimate costs using token usage and model pricing. |

**Key decision:** The cheapest model is not always the most economical choice. Model selection should also consider task success, quality, latency, and retries.

A useful efficiency metric is:

\[
\text{Cost per Successful Task} =
\frac{\text{Total Inference Cost}}
{\text{Successful Tasks}}
\]

## 7. Savings Estimation and Confidence

Each recommendation includes potential savings and supporting evidence.

### Infrastructure Savings

For supported EC2 instance transitions:

\[
\text{Monthly Savings} =
(\text{Current Hourly Price} -
\text{Proposed Hourly Price})
\times 730
\]

For scheduling:

\[
\text{Monthly Savings} =
\text{Hourly Price}
\times 730
\times
\left(1-\frac{50}{168}\right)
\]

These are estimates based on pricing and operating assumptions, not verified savings.

### Confidence Evaluation

Confidence considers the observation period and telemetry coverage.

The current infrastructure formula is:

\[
\text{Confidence} =
\text{Base Confidence}
\times
\min\left(1,\frac{\text{Observed Days}}{14}\right)
\]

Incomplete telemetry coverage can further reduce confidence.

**Key decision:** A recommendation with insufficient evidence should not receive the same confidence as one supported by consistent historical data.

## 8. Crucial Engineering Decisions

- **Separate infrastructure and AI analyzers:** Their cost structures and optimization requirements are different.
- **Combine billing and telemetry:** Avoid recommending optimization based only on high expenditure.
- **Use historical patterns:** Make decisions using observed workload behavior rather than isolated measurements.
- **Keep rules modular:** Allow optimization logic to evolve independently of the processing pipeline.
- **Make recommendations explainable:** Include the reason, proposed action, estimated savings, confidence, and supporting evidence.
- **Avoid automatic infrastructure changes:** Keep recommendations subject to engineering approval.
- **Separate actual charges from estimates:** Reference pricing and calculated savings must not be presented as verified billing outcomes.

## 9. Challenges Faced and How They Were Solved

### 1. Integrating Billing and Telemetry

**Challenge:** Financial records and operational measurements have different structures and time dimensions.

**Approach:** Integrate datasets using resource identifiers and relevant time information to build consolidated resource-level records.

### 2. Avoiding Unsafe Rightsizing

**Challenge:** Low average utilization can hide peak resource requirements.

**Approach:** Use p95 CPU and memory metrics alongside latency, errors, and performance thresholds.

### 3. Incorrect Error-Threshold Evaluation

**Challenge:** Comparing accumulated monthly errors directly against an hourly threshold incorrectly classified resources as high-risk.

**Approach:** Evaluate errors relative to observed hours to calculate an hourly error rate.

### 4. Incomplete Telemetry

**Challenge:** Missing observations can make a resource appear underutilized.

**Approach:** Evaluate observed days and telemetry coverage before generating recommendations.

### 5. AI Cost Optimization

**Challenge:** Lower token consumption or cheaper models do not automatically mean lower cost per successful task.

**Approach:** Consider model selection, request complexity, retries, and task outcomes together.

### 6. Missing Pipeline Outputs

**Challenge:** The recommendation engine encountered a missing `ai_candidates` dataset because AI cost calculation and AI recommendation generation were separate processing stages.

**Approach:** Integrate the AI analyzer into the pipeline before recommendation generation.

### 7. Debugging Spark Processing

**Challenge:** A downstream failure made it difficult to identify whether the issue originated in data integration, analysis, or recommendation generation.

**Approach:** Inspect intermediate Parquet datasets independently using record counts, schemas, and sample records.

### 8. Estimating Savings Reliably

**Challenge:** Estimated savings do not guarantee actual reductions in cloud expenditure.

**Approach:** Preserve pricing assumptions and distinguish projected savings from verified financial results.

## 10. Technology Stack

| Technology | Purpose |
|---|---|
| **Python** | Core application and optimization logic |
| **PySpark** | Data integration and processing |
| **FastAPI** | Backend APIs and pipeline execution |
| **PostgreSQL (Neon)** | Recommendation storage |
| **SQLAlchemy** | Database interaction |
| **React** | Frontend dashboard |
| **Vite** | Frontend tooling |
| **Parquet** | Intermediate processed datasets |

---

**Cloud Cost Optimizer aims to transform cloud cost monitoring into evidence-driven optimization, helping engineers identify where expenditure can be reduced without blindly sacrificing performance or AI application quality.**