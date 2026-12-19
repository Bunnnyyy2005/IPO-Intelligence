# IPO Intelligence project report

An engineering and evaluation guide to a research dashboard for Indian Mainboard initial public offerings.

## What the system answers

A user can estimate the first trading price of an IPO, inspect the data behind the estimate and ask questions about the issuer's Red Herring Prospectus (RHP). The application distinguishes a provisional estimate for an open offer from a replay that uses final demand.

| Measure | Observed result | What it means |
| --- | --- | --- |
| Closing return error | 9.61 percentage points | Mean absolute error on 50 test offers |
| Direction | 37 of 50 correct | Equal to predicting a gain every time |
| Financial arithmetic | 200 of 200 correct | Four calculation types on 100 issuers |
| Faithfulness | 88.60% | Average DeepEval score on these answers |

## How to read the evidence

The forecast and the filing assistant solve different problems. A verified balance sheet comparison can be correct even when the listing forecast is wrong. The price model learns from historical IPOs. The chatbot retrieves and explains records from a selected filing.

The best evidence of improved performance is narrower than a guarantee of profitable listings. The closing blend reduced test error slightly relative to the neural baseline. Adding column labels and calculation steps improved the judges' contextual relevance scores, while answer relevance fell.

## Guide to this report

- Pages 2 and 3 follow a dashboard request and examine the underlying data.
- Pages 4 and 5 explain forecasting, retrieval, calculation and citation handling.
- Pages 6 and 7 compare forecasts and GraphRAG results against baselines.
- Pages 8 and 9 cover alerts, infrastructure, source files and reproduction.
- Page 10 traces development and identifies the next validation priorities.

**Intended use** — Educational research and technical demonstration. Forecasts are estimates and can include losses. The filing remains the source for issuer facts.

---

## From an offer to a research note

The dashboard exposes three views. Live IPOs lists open offers. Analyze runs a job for a selected company or supplied filing. Results shows fixed benchmarks and a growing chart of predicted and observed listing gains.

![IPO Intelligence architecture](architecture.svg)

### One request from start to finish

1. The dashboard sends the selected offer to FastAPI. The server creates a job tied to an anonymous browser cookie and queues the work. The interface can show progress while the job runs.
2. The service uses the historical catalog or looks for a matching SEBI filing. It extracts terms and financial rows, checks available demand snapshots and chooses the applicable forecast.
3. The forecast service estimates a return and price. A parallel research path identifies filing passages about the business, offer, finances, valuation, risks and governance. Both contribute to the research note.
4. The user can download a PDF, open the underlying evidence, ask a question or select another issuer for comparison. A missing prospectus limits the analysis. A forecast may still be possible if enough offer data exists.

### Reading a provisional price

For an illustrative issue price of ₹200 and an estimated gain of 12%, the projected opening price is ₹200 × 1.12 = ₹224. The estimate concerns the first trade. A subsequent closing price can be different. An over-subscribed issue can still open below its issue price.

---

## Historical data and controls

The project links 827 issuers to original filing indexes, offer terms, bidding records and market history. The PDF collection is about 6.36 GB. The repository stores source links, filenames and checksums so that each document can be identified without distributing the PDFs.

| Split | IPOs | Listing dates | Positive listings |
| --- | --- | --- | --- |
| Training | 727 | 17 Mar 2005 to 2 Apr 2026 | 521 |
| Validation | 50 | 2 Apr to 17 Sep 2026 | 38 |
| Test | 50 | 17 Sep to 16 Dec 2026 | 37 |

The dates above come from the stored listing records. Adjacent splits share boundary dates. Some later offers opened before every training outcome was observable. Validation selected model combinations, and the test set has been inspected repeatedly. This is a fixed historical comparison with limited evidence about future offers.

### Subscription history

Of the 727 training rows, 350 have original subscription timestamps. Another 161 match two archives and 89 match one. The remaining 127 have unresolved provenance. Matches use listing date, issue price and company or demand agreement. Conflicting observations are rejected. Archives may share upstream data.

The daywise pipeline uses IPOji plus a documented Anand Rathi transcription. It retains observation dates, cumulative demand, source links and differences from closing figures. Training has 386 Day 1 histories, 386 Day 2 histories and 385 Day 3 histories. All 100 evaluation issuers have three observations. An extended issue can remain open beyond Day 3.

### Market and filing data

Daily index history spans 1 January 2004 to 18 December 2026 in the stored snapshot. Existing observations take precedence over Yahoo Finance and supplemental historical files. Disagreements and source mappings remain in data/processed. A missing observation stays missing.

PyMuPDF reads each page and can invoke local Tesseract OCR on sparse pages. The pipeline caches text by issuer and listing date. Extracted numbers can lose units, headings or footnotes. Verify the PDF before interpreting a row as a fiscal-year comparison.

---

## Forecast design and training

The target is 100 × (first exchange trade / issue price − 1). A positive label means a return above zero. The return estimate converts back to rupees by multiplying the issue price by one plus the predicted percentage divided by 100.

### From raw inputs to four feature groups

| Inputs | Count | Examples |
| --- | --- | --- |
| Offer | 3 | Price, size in crore rupees and lot size |
| Demand and derived terms | 7 | Four subscription multiples, category contrasts and ticket size |
| History and markets | 8 | Recent and sector gains, NIFTY changes, VIX, volatility and year |
| Filing | 19 | Face value, fresh share fraction, pages, 13 topic counts and three spreads |

The 37 inputs are paired with missing-value indicators. Training estimates medians and scales, disables sparse features and clips normalized values. Market rows precede the selected cutoff. Historical peer gains use earlier listings. The demand-free model masks lot size, demand and their derived features.

### Three neural architectures

**ANN baseline** — A feed-forward network uses 48 and 16 hidden units, GELU activations and dropout. It provides a simple comparison for the more complex networks.

**Fusion** — Four feature branches produce 16-dimensional tokens. Two-head self-attention exchanges information between them. A learned gate pools the tokens, a residual block refines them and a direct path carries offer and demand information to the outputs.

**DemandGRU** — Each completed session contributes four log multiples, four changes, four availability flags and one day indicator. A 16-unit recurrent state is gated against the static features. A direct path preserves demand levels. Training examples with unavailable demand receive lower weight.

### Training objective

Five seeds are averaged. The neural models use AdamW, a one-cycle learning rate, dropout, robust return loss, binary direction loss and quantile losses. The lower and upper heads target the 10th and 90th percentiles. The static networks use a training-only calibration slice. These bounds are approximate and do not guarantee coverage for a new issue.

---

## Filing research and evidence

GraphRAG combines a graph of filing relationships with passage search. The same structured financial rows support a separate calculation path. A generated paragraph cannot change a forecast.

### How a question is answered

1. The service scopes the search to the selected issuer and optional comparison issuer. It recognizes supported column arithmetic, requested executive roles and listing-risk questions.
2. For document search, the index preserves page and section identifiers. It links companies, sections, passages, topic mentions and explicitly identified executives. Training filings supply topic associations and inverse document frequencies.
3. BM25 matches words. TF-IDF with truncated SVD captures broader similarity. Graph traversal adds related passages, and exact row matches receive extra weight. Hosted embeddings and NVIDIA reranking can refine the candidates.
4. The service removes duplicate passages, selects relevant sentences from longer passages and asks the model to cite filing claims. It checks citation indexes and quoted figures against cited text or supplied model context. Unverified answers can trigger another retrieval pass or a local excerpt.
5. The interface renumbers retained citations and links them to the relevant PDF pages. A source can support a fact without explaining why a listing moved. The user should treat proposed explanations as hypotheses.

### Worked example from the benchmark

Sai Parenteral's revenue from operations on PDF page 33 shows 869.18, 1,631.06 and 1,537.61. Total assets on page 95 show 3,762.38, 2,723.91 and 2,681.01.

| Row | Relative change from column three to one |
| --- | --- |
| Revenue from operations | 100 × (869.18 − 1,537.61) / 1,537.61 = −43.472012% |
| Total assets | 100 × (3,762.38 − 2,681.01) / 2,681.01 = 40.334426% |

Subtracting the second change from the first gives **−83.806438 percentage points**. Assets show the larger relative change. The comparison follows printed order and makes no claim about fiscal periods. The calculator retains each original excerpt separately from its working.

---

## Forecast performance

Mean absolute error (MAE) measures the typical absolute difference between forecast and realized returns in percentage points. Lower values are better. Direction measures whether the listing gain was positive. Each test figure below uses 50 IPOs.

| Model at closing | Validation MAE | Test MAE | Combined MAE |
| --- | --- | --- | --- |
| ANN baseline | 12.75 | 9.79 | 11.27 |
| Fusion | 13.04 | 9.72 | 11.38 |
| Hybrid | 11.86 | 9.61 | 10.74 |

The closing blend gives equal weight to Fusion and gradient boosting. Its test MAE improvement over the ANN is about 0.18 points. The standalone Fusion network did slightly better on test MAE but worse on combined MAE than the ANN.

### When bidding history is available

The table shows the selected weights for the neural model, Extra Trees and gradient boosting, in that order. The training process searches quarter-step weights on validation MAE and retains at least 25% neural weight. The classifier for direction is selected separately.

| Stage | Weights in percent | Test MAE | Validation direction | Test direction |
| --- | --- | --- | --- | --- |
| Day 1 | 50 / 0 / 50 | 11.22 | 78% | 72% |
| Day 2 | 25 / 50 / 25 | 10.71 | 84% | 64% |
| Day 3 | 25 / 75 / 0 | 9.78 | 92% | 72% |
| Closing | 50 / 0 / 50 | 9.61 | 90% | 74% |

Without a completed snapshot, the demand-free Fusion model recorded 16.25 points of test MAE. Historical evaluations use the recorded issue price and size as proxies for terms available during bidding. These comparisons do not simulate exact intraday conditions.

### What 74 percent means

The closing gradient boosting classifier identified 27 of 37 positive listings and 10 of 13 flat or negative listings. It missed 10 gains and predicted gains for three non-positive cases. Always predicting a gain also produces 37 correct calls. The classifier offers a different error pattern, with no improvement in raw test accuracy over that simple rule.

---

## GraphRAG evaluation

The automated bank contains 200 questions across 100 IPOs. Each split contributes 100 questions. Fifty cases exercise each operation — relative change, ratio of ratios, range divided by mean, and a normalized difference of changes. Some cases compare two companies.

### Matched DeepEval comparison

Both runs use the same prompts, issuer selection and reference rows. The evaluator removes PDF page hints. Each native metric covers all 200 answers per version, giving 1,200 scores. The earlier responses were saved before the evidence changes and rescored with the same evaluation code.

| Metric | Earlier hybrid | Revised evidence | Change in points |
| --- | --- | --- | --- |
| Contextual relevance | 56.38% | 79.76% | +23.38 |
| Faithfulness | 84.19% | 88.60% | +4.41 |
| Answer relevance | 98.93% | 93.78% | −5.15 |
| Mean response time | 0.342 s | 0.351 s | +0.009 s |

Contextual relevance asks how much retrieved information helps with the question. Faithfulness asks whether the answer is supported by the supplied context. Answer relevance measures how directly the response addresses the question. The revised system provided clearer support, but the added explanation coincided with lower answer relevance.

### Independent checks

All 400 cited excerpts matched their expected issuer, page and row. Decimal arithmetic reproduced 400 intermediate values and 200 final results to six decimals. Recall at five was 100%. Precision at five was 40%, the maximum when only two rows are marked relevant and the denominator is fixed at five.

The dashboard shows a separate multi-hop retrieval benchmark with 200 comparisons. Precision at five was 69.20% and recall at five was 86.50%. Recall at ten reached 86.62% and mean reciprocal rank was 0.995.

The evaluator sees labeled calculations alongside extracted values. Its faithfulness score therefore includes calculator evidence. The separate source checks guard against arithmetic errors. Provider availability changes which judges respond, so small differences can reflect judge variation.

### Limits of the benchmark

The question bank is machine-generated and all 200 cases used the local calculator. The 0.351-second mean excludes HTTP transport, report generation and judging. A separate regression passed 16 executive and listing-risk questions with eight of eight reference-page checks. Broader conversational quality requires a more diverse benchmark.

---

## Deployment and notifications

The production dashboard runs on an Azure virtual machine in India South Central. Caddy handles HTTPS and proxies requests to one FastAPI worker inside Docker. Static HTML, CSS and JavaScript are served by the application. Node.js is optional for local launch.

### How providers are used

| Service | Role in the deployed design |
| --- | --- |
| Groq | First chat route using GPT OSS 120B |
| Google AI Studio | Gemini Flash Lite generation and Gemini Embedding 2 |
| OpenRouter | Free model routing for fallback chat |
| NVIDIA NIM | Nemotron reranking, fallback embeddings and chat |

Uncached requests rotate through eligible keys, trying each once per routing call. Rate limits pause a key for the affected operation. A disabled account isolates its key across operations for at least 24 hours. A reranking outage can leave chat available.

### Private MLflow monitoring

MLflow records provider attempts and overall report and question outcomes. A cache hit reuses an earlier result without calling the provider. A local calculator answer can also complete without a cloud request. The dashboard tracks latency and fallback frequency without storing prompts, answers or secrets. Training experiments are outside this scope.

### A daily alert in practice

1. At 3 PM India time the scheduler asks for a fresh exchange snapshot. It checks active offers and retries incomplete work within the first 15 minutes of the hour.
2. It uses completed daywise observations only. A same-day record is accepted after 6 PM India time. At 3 PM, displayed intraday demand cannot become that day's completed model input.
3. Once the batch is complete, the service selects the highest gain strictly above 20%. A gain of exactly 20% does not qualify. With no qualifying offer, the service sends no recommendation.
4. A recipient must confirm an emailed link within 30 minutes. Neon PostgreSQL holds subscription and delivery records. A private MCP mail process uses SMTP to send the educational note and PDF, including an unsubscribe link.

### Tracking newly listed IPOs

The chart covers 827 historical offers, including 727 training replays. For new issues an hourly check pairs the last saved 3 PM forecast with the NSE final issue price and listing-day open. An unmatched offer waits for verified data. The chart offers individual listings, yearly means and a year filter. New observations leave the original benchmark unchanged.

### Operational boundaries

Public filings can use external providers. Uploaded filings require consent for external processing. The server retains jobs and cached responses on disk. Browser isolation does not provide automatic deletion. Service availability depends on Azure credits, provider limits and upstream exchange and filing access. A configured scheduler alone cannot confirm future email delivery.

---

## Repository and reproduction

The repository separates source code and structured research inputs from generated models and private runtime data. The same application handles live offers and historical replays through different input paths.

| Location | Responsibility |
| --- | --- |
| backend/main.py | FastAPI routes, asynchronous jobs, predictions and PDF access |
| backend/ingestion.py and features.py | Page extraction, filing features, historical peers and market cutoffs |
| backend/live.py and subscriptions.py | Active NSE issues, SEBI filing lookup and completed demand |
| backend/model.py | ANN, Fusion, DemandGRU, model blending and direction |
| backend/history.py | Historical replay, saved forecasts and NSE listing matches |
| backend/graphrag.py and financial.py | Graph retrieval, citations and deterministic arithmetic |
| backend/providers.py and report.py | Cloud routing and generation of research notes |
| backend/tracking.py and deploy/mlflow.sh | Queue request metadata and run the private MLflow server |
| backend/accounts.py and alerts.py | Browser isolation, subscriber consent, scheduling and mail |
| frontend and deploy | Dashboard assets, launch configuration and HTTPS proxy |
| data and scripts | Split tables, filing manifests, historical backfill and source audit |
| evaluation and tests | Benchmark construction, native DeepEval scoring and regressions |

### Reproduce the experiments

1. Create the Python environment and install requirements.txt. A fresh checkout can serve the dashboard and catalog. Full historical RHP analysis needs the original PDFs.
2. Restore the three filing folders using the manifests. Verify each SHA-256 checksum. Build the page cache before extracting features or fitting models.
3. Train the static models, daily networks, blends and direction models in order. Store the generated weights under artifacts/models. Keep the fixed validation and test splits unchanged.
4. Rebuild retrieval statistics, then run the 200 prompts under a new benchmark name. Generate, judge and score in separate stages. Verify 200 scores for each native metric.
5. Run the automated tests. Confirm the dashboard, evidence links, prediction and PDF download before replacing the active container.

The companion setup guide contains commands and environment settings. The project excludes environment files, subscriber records, user uploads, caches, original PDFs and trained binary files from version control.

---

## Development record and next steps

The project evolved from a historical listing predictor into a deployed research tool. The main engineering changes addressed incomplete demand history, unsupported arithmetic and provider availability.

| Stage | Work completed | Evidence or remaining gap |
| --- | --- | --- |
| Data preparation | Organized 827 listing records, indexed prospectuses and audited gaps | 127 training rows retain unresolved subscription provenance |
| Forecasting | Added Fusion, completed-day GRU models and tree blends beside the ANN | Closing test MAE reached 9.61 points |
| Research assistant | Added issuer graphs, hybrid retrieval and page-linked answers | The original cloud run returned excerpts on 108 of 200 cases |
| Calculation support | Moved four supported operations to a local calculator | All 200 expected results reproduced |
| Evidence refinement | Added labeled columns, visible calculations and source checks | Contextual relevance rose by 23.38 points in matched scoring |
| Deployment | Moved the application to Hyderabad and enabled confirmed alerts | Public dashboard, live data, reports and PDF access verified |
| Provider resilience | Added per-key rotation, cooldowns and bounded failover | Shared quotas can still cause fallback |
| Results dashboard | Added year filters and hourly listing checks | Two historical openings verified against NSE |
| Observability | Added MLflow and separate cooldowns for each operation | 26 tests passed. Verified report, chat and provider events |

### Where additional work has the most value

**Prospective evaluation** — Use the saved pre-listing forecasts to compare against simple baselines and record absolute error, balanced direction accuracy and interval coverage. A larger untouched sample would clarify how well performance transfers to new issues.

**Broader questions** — Add independent examples covering litigation, use of proceeds, management changes, conflicting tables, unsupported requests and cross-company comparisons. Track citation accuracy and appropriate abstention alongside judge scores.

**Operations** — Review provider errors and tail latency in MLflow. Check stale feeds and scheduled delivery separately. Define a retention period for uploads and conversations. Verify billing and quota limits before expanding usage.

### Conclusion

The dashboard can connect a forecast to its inputs and a filing answer to its source. The strongest measured result is reliable arithmetic on supported rows. The main unresolved question is whether forecasts consistently outperform simple alternatives on future IPOs.
