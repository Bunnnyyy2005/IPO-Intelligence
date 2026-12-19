# IPO Intelligence

An educational research dashboard for Indian Mainboard IPOs. It estimates the first trading price, shows which inputs shaped the estimate, and answers questions with page links to the company's Red Herring Prospectus (RHP).

**[Open the dashboard](https://ipo-intelligence.indiasouthcentral.cloudapp.azure.com/)** · [Project report](docs/report.md) · [Download PDF](docs/IPO-Intelligence.pdf) · [Setup and evaluation](docs/setup.md)

## Try it

1. Choose an open offer in **Live IPOs** or select a listed company in **Analyze**.
2. Review the issue terms, subscription history and estimated gain. Download the research note as a PDF.
3. Ask **“Who was the CEO at the time of filing?”** or **“What is the percentage change in total assets from column three to column one?”** Open a citation to check the source.
4. Open **Results** for stage-by-stage forecasts, current DeepEval scores, evidence retrieval and the interactive listing chart. Select a year, switch to yearly averages, or point to a company to compare predicted and actual gains.

The chart starts with 827 historical estimates, including 727 training replays. For new Mainboard offers the service pairs the last saved 3 PM IST forecast during bidding with the [NSE](https://www.nseindia.com/market-data/all-upcoming-issues-ipo) issue price and listing-day open. It checks hourly and skips offers without a saved forecast or confirmed price. New points do not alter benchmark scores.

Live estimates use completed bidding days when available. Intraday demand is displayed separately. An optional email alert sends the highest qualifying estimate above 20% after the daily 3 PM IST check.

## How it works

![Architecture showing how FastAPI connects offer data, forecasts, prospectus retrieval, reports, alerts and private MLflow monitoring](docs/architecture.svg)

- **Forecasts** combine issue terms, demand, market history and filing features. PyTorch models and tree ensembles estimate the listing return. A separate classifier can disagree with its sign.
- **Filing research** uses GraphRAG to find supporting passages. A local calculator handles supported financial comparisons. Other questions can use Groq, Google, OpenRouter or NVIDIA.
- **Delivery** uses a plain HTML, CSS and JavaScript dashboard, FastAPI, downloadable reports and optional confirmed email subscriptions.
- **Provider routing** rotates eligible keys and handles chat, embedding and reranking failures separately. Chat can continue during a reranking outage.
- **[MLflow monitoring](docs/setup.md#private-mlflow-monitoring)** records latency, retries, cache hits and fallback outcomes on a private server. Prompts, answers and credentials stay out of MLflow.

## Results at a glance

| Check | Result | Scope |
| --- | ---: | --- |
| Closing return error | 9.61 percentage points | Mean absolute error on 50 test IPOs |
| Closing direction | 74% | 37 of 50 correct, equal to always predicting a gain |
| Financial calculations | 200 / 200 | Four automatically generated question types |
| DeepEval faithfulness | 88.60% | All 200 financial answers |
| DeepEval contextual relevance | 79.76% | Same 200 answers |
| DeepEval answer relevance | 93.78% | Same 200 answers |
| Precision@5 / Recall@5 | 69.20% / 86.50% | Separate 200 multi-hop comparisons |

[Machine-readable results](docs/results.json)

The dataset contains 727 training, 50 validation and 50 test IPOs. These historical results do not establish future trading performance. The [report](docs/report.md) explains the split, baselines, limitations and full evaluation.

## Run locally

Use Python 3.13 from the project root. This example starts the dashboard in PowerShell with hosted AI calls disabled.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
$env:IPO_OFFLINE = "1"
.venv\Scripts\python -m uvicorn backend.main:app --host 127.0.0.1 --port 8015
```

Open [localhost:8015](http://127.0.0.1:8015/). A fresh clone includes the catalog, structured datasets, benchmark and source code. **Full historical analysis requires the original PDFs and trained models.** Follow the [rebuild guide](docs/setup.md) or use the hosted dashboard. Live market lookups still need internet access.

## Repository

| Directory | Purpose |
| --- | --- |
| [backend](backend/) | API, data extraction, models, GraphRAG, PDF reports and alerts |
| [frontend](frontend/) | Dashboard and optional Node.js launcher |
| [data](data/) · [scripts](scripts/) | Split records, filing indexes, source notes and data preparation |
| [evaluation](evaluation/) · [tests](tests/) | Benchmarks, DeepEval scoring and regression tests |
| [deploy](deploy/) · [docs](docs/) | Container configuration, MLflow setup, architecture and project report |

For education and research. Forecasts can be wrong. Check the filing, market conditions and risks before making financial decisions.
