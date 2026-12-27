# Cloud Cost Optimizer

**An evidence-driven cost optimization platform for cloud infrastructure and AI workloads.**

Cloud Cost Optimizer analyzes cloud billing data, infrastructure telemetry, and AI usage logs to identify opportunities to reduce operational costs without blindly compromising application performance.

The platform transforms raw usage and performance data into actionable, explainable, and ranked optimization recommendations. Rather than simply identifying expensive resources, it evaluates whether those resources are actually overprovisioned, underutilized, inefficiently scheduled, or using more AI resources than their workloads require.

---

## 1. The Problem

Cloud spending is becoming increasingly difficult to control as organizations adopt more infrastructure services and integrate AI into their applications.

Traditional cost monitoring tools primarily answer:

- How much are we spending?
- Which service or resource costs the most?
- How has our spending changed?

However, knowing where money is being spent does not necessarily explain how to reduce it safely.

For example:

- An expensive EC2 instance might be heavily utilized and should not be downsized.
- A relatively expensive instance might have consistently low CPU and memory utilization, indicating possible overprovisioning.
- A development instance might remain active outside working hours despite having little activity.
- An AI application might repeatedly use a powerful model for tasks that could potentially be handled by a less expensive model.
- Large prompts, unnecessary context, repeated requests, and excessive output tokens can increase AI inference costs.

The central problem is therefore not simply identifying expensive resources.

**It is identifying which resources and workloads can be optimized, why they should be optimized, how much they could save, and what performance risks must be considered.**

## 2. What the Project Solves

Cloud Cost Optimizer addresses two major areas of cloud expenditure.

### A. Infrastructure Cost Optimization

The platform analyzes AWS Cost and Usage Report (CUR) data alongside infrastructure telemetry to identify opportunities such as:

- EC2 instance rightsizing.
- Memory-related instance optimization.
- Scheduling non-production resources.
- Identifying resources with utilization patterns that indicate potential overprovisioning.
- Estimating potential savings while considering performance-related evidence.

The key principle is that **cost data alone is insufficient for making infrastructure optimization decisions**.

A resource should not be recommended for downsizing simply because it is expensive. Its utilization, performance, observation period, and available telemetry must also be evaluated.

### B. AI Usage Cost Optimization

AI applications introduce another category of cloud expenditure: model inference.

The platform analyzes AI gateway or application usage logs to understand:

- Model usage patterns.
- Input and output token consumption.
- Estimated inference costs.
- Request latency and retry behavior.
- Request types and prompt-related patterns.
- Opportunities for more efficient model selection and usage.

Potential optimization strategies include:

- Model routing based on task complexity.
- Avoiding unnecessarily powerful models for simpler tasks.
- Reducing unnecessary prompt and context tokens.
- Identifying repeated requests that may benefit from caching.
- Reducing excessive output generation.
- Investigating repeated requests and retry patterns.
- Evaluating cost in relation to successful task completion.

The objective is not to select the cheapest model for every request. It is to find a cost-efficient approach that can still satisfy the application's quality and performance requirements.

---

## 3. Overall Architecture

The project follows a data-driven processing architecture.

```mermaid
flowchart TD
    A[AWS CUR Data] --> D[Data Ingestion]
    B[Infrastructure Telemetry] --> D
    C[AI Usage Logs] --> D

    D --> E[Input Validation and Normalization]
    E --> F[PySpark Processing]

    F --> G[Infrastructure Analysis]
    F --> H[AI Usage Cost Analysis]

    G --> I[Infrastructure Rules Engine]
    H --> J[AI Optimization Analyzer]

    I --> K[Savings Estimation]
    J --> K

    K --> L[Confidence Evaluation]
    L --> M[Recommendation Generation]
    M --> N[Recommendation Ranking]

    N --> O[PostgreSQL]
    O --> P[FastAPI Backend]
    P --> Q[React Dashboard]
```

### Main Processing Stages

| Stage | Responsibility |
|---|---|
| Data Ingestion | Accept CUR, telemetry, and AI usage CSV files. |
| Validation | Check input formats and required columns. |
| Integration | Combine cost and performance information using resource identifiers and relevant time dimensions. |
| Cost Analysis | Calculate infrastructure and AI usage costs. |
| Optimization Analysis | Apply infrastructure and AI-specific optimization logic. |
| Savings Estimation | Calculate potential financial benefits. |
| Confidence Evaluation | Assess the strength of available evidence. |
| Recommendation Engine | Generate structured recommendations. |
| Ranking Engine | Prioritize recommendations. |
| Storage | Persist recommendations in PostgreSQL. |
| API and Dashboard | Expose results through FastAPI and React. |

PySpark is used for data processing, while FastAPI and PostgreSQL handle application-level operations and recommendation storage.

---

## 4. Data Sources and Integration

The platform works with three primary datasets.

### 4.1 AWS Cost and Usage Report (CUR)

CUR provides the financial side of the analysis.

Important fields include:

- `usage_date`
- `resource_id`
- `service`
- `usage_type`
- `usage_quantity`
- `cost`
- `instance_type`
- `environment`

This dataset helps determine the actual recorded expenditure associated with cloud resources.

### 4.2 Infrastructure Telemetry

Billing data does not explain whether an infrastructure resource is being utilized efficiently.

Telemetry provides the operational evidence required for that decision.

Important fields include:

- `timestamp`
- `resource_id`
- `cpu_utilization`
- `memory_utilization`
- `avg_latency_ms`
- `error_count`

The platform uses this information to understand utilization and performance behavior over the observation period.

### 4.3 AI Usage Logs

AI usage logs provide visibility into inference-related expenditure.

Important fields include:

- `timestamp`
- `application`
- `model`
- `input_tokens`
- `output_tokens`
- `latency_ms`
- `retry_count`
- `request_type`
- `request_id`
- `prompt_hash`
- `prefix_hash`
- `prefix_tokens`
- `status`
- `outcome`

These fields support cost analysis and investigation of inefficient AI usage patterns.

### Why Data Integration Matters

The three datasets answer different questions:

| Dataset | Question answered |
|---|---|
| CUR | How much did the resource cost? |
| Infrastructure Telemetry | How was the resource utilized, and what was its performance? |
| AI Usage Logs | Which models and request patterns contributed to inference costs? |

Combining these sources allows the platform to move beyond cost reporting and toward evidence-based optimization.

Resource identifiers and relevant time dimensions are particularly important when correlating infrastructure costs with telemetry.

---

## 5. Infrastructure Optimization Logic

Infrastructure recommendations are generated using rule-based analysis.

The rules consider utilization, resource configuration, cost, performance, and observation quality.

The current infrastructure rules are organized into three main categories.

### Rule R1: EC2 Rightsizing

**Objective:** Identify EC2 instances that may be running with more compute capacity than their workload requires.

The current implementation evaluates supported instance transitions:

| Current instance | Proposed instance |
|---|---|
| `m5.2xlarge` | `m5.xlarge` |
| `m5.xlarge` | `m5.large` |

The decision considers:

- CPU p95 utilization.
- Memory p95 utilization.
- Performance risk.
- Current instance type.
- Available reference pricing.

The current rule requires:

- CPU p95 below 30%.
- Memory p95 below 40%.
- Doubled CPU and memory p95 estimates remaining below 70%.
- A supported smaller instance type.
- A positive estimated price difference.

Using p95 rather than average utilization is an important decision.

Average utilization can hide short periods of high resource consumption. The 95th percentile provides a more conservative view of typical high utilization and helps avoid recommending downsizing based only on low averages.

### Rule R2: Memory Optimization

**Objective:** Identify workloads that may benefit from a memory-oriented instance configuration.

The current implementation evaluates:

`m5.xlarge → r5.large`

The rule considers:

- CPU p95 below 30%.
- Memory p95 above 70%.
- Potential pricing differences.
- Workload compatibility and memory headroom.

This recommendation is treated as a review opportunity rather than an automatic infrastructure change.

A lower estimated price does not automatically mean that an alternative instance is suitable for every workload.

### Rule R3: Non-Production Scheduling

**Objective:** Identify non-production EC2 resources that may not need to run continuously.

The current implementation examines usage patterns across weekdays, weekends, and off-hours.

The proposed schedule is:

- Weekdays: 09:00–19:00 UTC.
- Outside those hours: potential non-running periods, subject to workload validation.

The rule evaluates:

- Average off-hours CPU below 5%.
- Memory utilization no greater than 70%.
- Latency below the defined threshold.
- Error counts within the defined threshold.
- At least three observed days for usable time slots.
- At least 80% coverage of expected off-hours slots.

The scheduling recommendation is deliberately conservative.

A resource is not considered suitable for scheduling simply because its average CPU utilization is low. The platform also checks memory, latency, errors, and historical observation coverage.

No automatic shutdown is performed.

---

## 6. AI Usage Optimization

AI inference costs require a different approach from infrastructure optimization.

An EC2 instance has measurable compute utilization and infrastructure pricing. An AI request has token consumption, model selection, task complexity, and potentially different quality requirements.

Therefore, infrastructure rules cannot simply be reused for AI workloads.

The AI analysis is designed around several optimization areas.

### 6.1 Model Selection and Routing

Not every AI request requires the same reasoning capability.

For example:

- Simple classification or extraction tasks may not require a highly capable model.
- Moderate tasks may use a balanced model.
- Complex reasoning tasks may require a more capable model.

The objective is to identify opportunities for routing requests to appropriately capable models, with escalation when necessary.

### 6.2 Token Efficiency

The platform examines input and output token consumption.

Potential inefficiencies include:

- Repeated instructions in prompts.
- Unnecessarily large context windows.
- Redundant conversation history.
- Excessively long responses.
- Repeated information being sent to the model.

Reducing unnecessary tokens can lower inference costs without necessarily changing the model.

### 6.3 Repeated Requests and Caching

Prompt hashes and prefix hashes provide useful signals for identifying repeated or shared prompt content.

These signals can help investigate:

- Repeated requests.
- Reusable prompt prefixes.
- Opportunities for response caching.
- Opportunities for prompt-prefix caching.

A matching hash is evidence of similarity, not proof that two requests can safely share a cached response. Cache correctness requires additional validation of request parameters and application context.

### 6.4 Retry and Request Analysis

Repeated requests and retry counts can increase inference expenditure.

The platform considers retry-related information to identify patterns worth investigating.

The important distinction is between legitimate retries and unnecessary repeated execution.

### 6.5 Cost Per Successful Task

Reducing token consumption alone is not sufficient.

A model that costs less but fails to complete the task may increase total expenditure through retries or additional requests.

A more meaningful evaluation is:

**Cost per successful task = Total inference cost / Number of successful tasks**

This encourages optimization that considers both cost and task outcomes.

---

## 7. Savings Estimation

Every recommendation should explain its potential financial impact.

The platform calculates estimated savings using the relevant pricing and usage information.

### Infrastructure Rightsizing

For supported instance transitions:

\[
\text{Monthly Savings} =
(\text{Current Hourly Price} -
\text{Proposed Hourly Price})
\times 730
\]

### Non-Production Scheduling

The current implementation estimates scheduling savings using:

\[
\text{Monthly Savings} =
\text{Hourly Price}
\times 730
\times
\left(1-\frac{50}{168}\right)
\]

This assumes 50 running hours per week instead of continuous operation.

It is a theoretical estimate based on the proposed schedule, not a verified reduction in actual billing.

### AI Inference

AI cost estimation uses input and output token consumption alongside model pricing information.

The analysis distinguishes recorded usage from pricing-based estimates.

This distinction is important because usage logs do not necessarily contain the actual amount charged by the cloud provider for every request.

**Estimated savings must never be presented as realized savings.**

Actual savings require implementing a recommendation and comparing subsequent billing and performance data.

---

## 8. Confidence and Recommendation Ranking

A recommendation can be financially attractive but still have insufficient supporting evidence.

For example:

- A resource may have low utilization but only a few hours of telemetry.
- A resource may appear underutilized because telemetry coverage is incomplete.
- A recommendation may depend on reference pricing rather than verified billing rates.

The platform therefore treats recommendation confidence separately from estimated savings and performance impact.

### Confidence Evaluation

The current infrastructure confidence logic considers the observation period:

\[
\text{Confidence} =
\text{Base Confidence}
\times
\min\left(1,\frac{\text{Observed Days}}{14}\right)
\]

An additional penalty is applied when available telemetry coverage is below 80%.

This prevents short or incomplete observation periods from receiving the same confidence as stronger historical evidence.

### Recommendation Ranking

The recommendation pipeline generates structured recommendations and passes them through a ranking stage.

The intended prioritization considers factors such as:

- Potential financial savings.
- Confidence in the underlying evidence.
- Performance impact.
- Recommendation category.
- Supporting usage and pricing information.

The purpose is to help users focus on recommendations that are both financially meaningful and sufficiently supported.

---

## 9. Crucial Engineering Decisions

Several decisions shaped the design of this project.

### 9.1 Separate Infrastructure and AI Optimization

Infrastructure and AI workloads have fundamentally different cost structures.

Infrastructure optimization requires resource utilization, instance pricing, and operational performance.

AI optimization requires model pricing, token consumption, request characteristics, and task outcomes.

Keeping the analyzers separate makes the system easier to extend without mixing unrelated optimization logic.

### 9.2 Use Actual Usage Data Instead of Cost-Only Rules

An expensive resource is not necessarily inefficient.

The platform combines billing data with telemetry to avoid treating high expenditure as automatic evidence of overprovisioning.

### 9.3 Use Historical Patterns Instead of Single Measurements

One low CPU measurement should not trigger a scheduling or rightsizing recommendation.

The system examines historical patterns, observation days, and telemetry coverage to make recommendations more defensible.

### 9.4 Keep Recommendations Explainable

A recommendation should not simply say that a resource needs optimization.

It should provide:

- The resource being analyzed.
- The identified issue.
- The proposed action.
- The estimated savings.
- The performance impact.
- Confidence information.
- Supporting evidence.

This makes it easier for engineers to evaluate and challenge recommendations.

### 9.5 Separate Rules from the Pipeline

Infrastructure optimization logic is maintained separately from Spark processing and recommendation storage.

This allows rules to evolve without rewriting the entire processing pipeline.

### 9.6 Avoid Automatic Infrastructure Changes

The platform is designed as a decision-support system.

It identifies opportunities and provides evidence, but does not automatically resize or shut down production resources.

Human validation is particularly important when performance and availability are involved.

### 9.7 Distinguish Actual Charges from Reference Pricing

Some infrastructure pricing information may be based on reference assumptions rather than verified resource-specific effective rates.

Similarly, AI costs may be estimated using model pricing and token consumption.

The platform must preserve this distinction instead of presenting every calculated amount as an actual provider charge.

---

## 10. Challenges Faced During Development

### Challenge 1: Connecting Financial and Operational Data

CUR and telemetry describe different aspects of cloud resources.

Billing records contain financial usage, while telemetry contains operational measurements.

**Approach:** Integrate the datasets using resource identifiers and relevant time information, then build consolidated resource-level records.

### Challenge 2: Avoiding Incorrect Rightsizing Recommendations

An instance with low average CPU could still experience high utilization during peak periods.

Likewise, reducing compute capacity could create memory or latency problems.

**Approach:** Use p95 utilization, performance checks, supported instance transitions, and additional safety thresholds.

### Challenge 3: Distinguishing Monthly Errors from Error Rates

A particularly important issue emerged during pipeline validation.

The initial infrastructure risk check compared accumulated `total_errors` directly against a threshold intended to represent an error-rate limit.

This could reject a resource even when its average error rate was low.

For example, a resource with 708 errors across 720 observed hours has approximately 0.98 errors per hour.

Comparing 708 directly against a threshold of 15 would incorrectly classify it as high-risk.

The correct approach is to interpret errors relative to the observation period and use consistent units.

This issue was identified during debugging and required a correction to the risk-evaluation logic.

### Challenge 4: Handling Incomplete Telemetry

A resource may have billing data but insufficient telemetry to make a reliable optimization decision.

**Approach:** Evaluate observation days and coverage before accepting recommendations. Missing evidence should reduce confidence or prevent a recommendation rather than being treated as proof of low utilization.

### Challenge 5: Designing AI Optimization Beyond Token Counting

Reducing token usage is not necessarily equivalent to reducing the cost of completing a task.

A cheaper model might fail more often or require additional retries.

**Approach:** Analyze model selection, request complexity, token consumption, retries, and outcomes together. Evaluate efficiency in terms of successful task completion.

### Challenge 6: Missing Intermediate Pipeline Outputs

During development, the recommendation engine encountered a missing `ai_candidates` Parquet dataset.

The AI cost analysis step calculated usage costs, but the separate AI analyzer was responsible for generating optimization candidates.

This exposed an important architectural dependency: calculating AI costs and generating AI optimization recommendations are two distinct operations.

**Approach:** Make sure the AI analyzer is included in the processing sequence before the recommendation engine attempts to read its output.

### Challenge 7: Debugging Multi-Stage Spark Processing

A failure in a downstream stage does not necessarily mean the entire pipeline is incorrect.

For example, the infrastructure integration and Gold datasets were successfully generated even when the final candidate dataset was empty.

**Approach:** Inspect intermediate Parquet datasets independently, checking record counts, schemas, and sample records to identify the exact stage where expected records disappear.

### Challenge 8: Separating Estimated and Verified Savings

A calculated recommendation does not guarantee that the proposed change will produce the expected financial outcome.

**Approach:** Preserve pricing assumptions, supporting evidence, and estimation logic. Actual savings validation requires subsequent billing and performance observations.

---

## 11. Technology Stack

| Technology | Purpose |
|---|---|
| Python | Core application and optimization logic |
| PySpark | Data integration and large-scale processing |
| FastAPI | Backend APIs and pipeline execution |
| PostgreSQL (Neon) | Recommendation persistence |
| SQLAlchemy | Database interaction |
| React | Frontend application |
| Vite | Frontend development and build tooling |
| Pandas | Supporting data handling and validation |
| Parquet | Intermediate processed datasets |

---

## 12. Current Scope and Limitations

Cloud Cost Optimizer is a working prototype with an evolving optimization pipeline.

Its current scope should be understood clearly.

| Capability | Scope |
|---|---|
| CUR ingestion | CSV-based ingestion |
| Infrastructure telemetry ingestion | CSV-based ingestion |
| AI usage log ingestion | CSV-based ingestion |
| Infrastructure data integration | Implemented |
| Infrastructure usage patterns | Implemented |
| EC2 rightsizing rules | Implemented for supported instance transitions |
| Memory optimization rule | Implemented for a defined instance transition |
| Non-production scheduling analysis | Implemented with historical coverage checks |
| AI cost analysis | Implemented as a separate processing component |
| AI optimization analysis | Rule-based analyzer developed; pipeline integration and validation are important |
| Savings estimation | Implemented, with assumptions |
| Confidence evaluation | Implemented |
| Recommendation persistence | PostgreSQL-backed |
| Frontend dashboard | React-based application |
| Automatic infrastructure modification | Not implemented |
| Post-implementation savings verification | Not implemented |
| Continuous live monitoring | Not implemented |

### Important Limitations

- Current infrastructure rules cover a defined set of EC2 instance types and transitions, not every AWS service.
- Reference pricing assumptions may differ from actual effective cloud charges.
- AI inference costs depend on the accuracy and completeness of the model pricing information.
- Scheduling estimates assume a particular weekly operating schedule.
- Historical telemetry cannot guarantee future workload behavior.
- The platform does not independently verify savings after a recommendation is implemented.
- Recommendations require engineering review before execution.

These limitations are intentional areas for further development rather than reasons to treat estimated recommendations as guaranteed outcomes.

---

## 13. Future Development

The architecture provides a foundation for several extensions.

Potential improvements include:

- Broader AWS service coverage beyond the current EC2 rules.
- More comprehensive instance-family and workload compatibility analysis.
- Better pricing integration and effective-rate calculations.
- More advanced AI model-routing recommendations.
- Quality-aware model selection and escalation.
- Improved caching and prompt-efficiency analysis.
- More comprehensive anomaly and usage-pattern detection.
- Recommendation approval workflows.
- Post-change cost and performance validation.
- Historical recommendation effectiveness tracking.
- Continuous ingestion and monitoring.

A particularly important future improvement is a feedback loop that compares predicted savings with actual savings after an optimization is implemented.

This would allow the platform to learn which recommendations consistently deliver measurable results.

---

## 14. Project Philosophy

Cloud Cost Optimizer is built around a few core principles:

1. **Cost alone is not enough.** Financial data must be evaluated alongside actual usage and performance.
2. **Optimization must be workload-aware.** Different workloads require different optimization strategies.
3. **Evidence matters.** Recommendations should be supported by measurable data, not assumptions alone.
4. **Savings must be transparent.** Estimates, pricing assumptions, and verified savings should never be confused.
5. **Performance must be protected.** Reducing expenditure should not come at the cost of application reliability.
6. **Recommendations should be explainable.** Engineers should understand why an action is suggested before implementing it.

The ultimate goal is to move cloud cost management from passive expenditure monitoring to **intelligent, evidence-driven optimization of infrastructure and AI workloads**.