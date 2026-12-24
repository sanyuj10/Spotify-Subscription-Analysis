# AI Subscription Analytics Assistant
## An Independent Spotify Case Study

A Streamlit dashboard and AI assistant for an independent Spotify subscription analytics case study. It explores collections, payment failures, plan performance, and listener activity in India from January through June 2025 using locally generated case study records.

**March 2025 business question**

> Why did subscription revenue drop in March even though active users increased?

Cash collections fell 21.1% from ₹125,148.00 to ₹98,754.50, while unique active listeners rose 35.9% from 1,129 to 1,534. The accounting bridge reconciles the ₹26,393.50 decrease.

| February to March 2025 | Cash impact |
| --- | ---: |
| Change in list value of bills | +₹7,310.00 |
| Change in discounts | −₹17,394.50 |
| Change in uncollected charges after discounts | −₹16,309.00 |
| Net change | −₹26,393.50 |

March had 76 Household-to-Solo switches and converted 18.18% of eligible trials versus 61.11% in February. These are observed diagnostic signals. Switches, trials, new accounts and cancellations already influence the number and list value of bills. Adding separate estimated impacts to the bridge would risk double counting.

## Dashboard

Choose the full period, a quarter, or exact months on a discrete range slider. The overview KPI cards show the last selected month compared with its preceding calendar month. Chart tables provide exact values without needing to hover.

The assistant displays a newest-first session transcript, and each custom question is processed independently. The What-if simulator opens with the March 2025 case study and a 25% adjustment. Its chart applies the same selected adjustment to each month separately.


- **Overview** shows monthly KPIs, cash and listener trends, a collections waterfall, and configurable month-over-month flags.
- **Revenue & billing** shows cash share by plan, cash per paying subscription, failed payment value, and promotional discounts.
- **Audience & retention** shows trial conversion, trial volumes, cancellations, plan switches, and listening minutes.

The reporting-period filter applies to all three views. Export the selected monthly metrics as CSV or inspect the data, metric definitions, and SQL inside the app.

## Run locally

Use Python 3.12. In VS Code, open the extracted project folder and run these commands in PowerShell.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m streamlit run app.py
```

On macOS or Linux, use `python3.12 -m venv .venv` and replace `.\.venv\Scripts\python.exe` with `.venv/bin/python`.

The app generates the database on first launch. To rebuild it manually, stop the app, run `python generate.py` with the project environment, and restart.

### Enable custom questions with Gemini

The dashboard, two what-if scenarios, and ten built-in questions run offline. For custom questions, create `.streamlit/secrets.toml` locally:

```toml
GEMINI_API_KEY = "your-key-here"
```

The app defaults to `gemini-3.1-flash-lite` and optionally reads `GEMINI_MODEL`. The same values can be set as environment variables. Existing OpenAI configurations work as a fallback when a Gemini key is absent.

The assistant sends custom question text and aggregate query results to the selected provider. Keep credentials out of Git. Built-in questions use deterministic evidence-backed explanations.

### How the assistant works

1. The model selects a metric and date range with the `query_metric` tool. It may call several metrics to investigate a question.
2. Python compiles the argument values into one approved SQL template. It validates the month range, checks the SQL against the approved form, and parses it with SQLGlot as a single read-only statement.
3. DuckDB opens the database in read-only mode with external access disabled. Each result is capped at 200 rows, and requests are bounded to six tool attempts.
4. The app displays the explanation, chart, result table, dates and SQL. The prompt directs the model to clarify ambiguity and flag unsupported questions. Only the ten supported analytical routes are available.

## Project files

| File | Purpose |
| --- | --- |
| `app.py` | App entry point, assistant evidence and what-if controls |
| `dashboard.py` | Reporting filter, KPI cards, chart views, flags and CSV export |
| `generate.py` | Seeded NumPy/Faker generator and DuckDB writer |
| `analytics.py` | Metric SQL, validator, anomaly flags and scenario calculations |
| `assistant.py` | Built-in explanations and optional LLM tool calling |
| `CASE_STUDY.md` | Assumptions, definitions, tables and demo questions |
| `benchmark.csv` | 30 fixed question and answer fixtures |
| `benchmark.py` | Optional paid evaluation of live evidence routing |
| `tests/test_project.py` | Fixed answers, data integrity, validation and app interaction |
| `DEMO.md` | Two-minute script |
| `.github/workflows/tests.yml` | GitHub Actions test workflow |

## Checks

Run `python -m pytest -q` to verify the analytical queries, March collections bridge, data relationships, query validation, and offline app workflow. After configuring the OpenAI API key for the optional benchmark runner, use `python benchmark.py --limit 5` to evaluate tool routing.

## Publish to GitHub

1. Create an empty repository on [GitHub](https://github.com/new). Leave the README, license, and Git ignore options unchecked because the local project already contains files.
2. Open PowerShell in the project folder and run:

   ```powershell
   git init -b main
   git add .
   git status --short
   ```

   Review the staged list. The project ignores `.venv`, `.streamlit/secrets.toml`, `.env`, and generated DuckDB files.

3. Replace `YOUR_USERNAME` and `YOUR_REPO` below with the new repository details.

   ```powershell
   git commit -m "Publish subscription analytics dashboard"
   git remote add origin https://github.com/YOUR_USERNAME/YOUR_REPO.git
   git push -u origin main
   ```

   If your folder already has a Git repository, check `git status` and `git remote -v` before adding or changing a remote.

## Deploy

### Streamlit Community Cloud

Connect your GitHub account in [Streamlit Community Cloud](https://share.streamlit.io/). Select the repository, the `main` branch, and `app.py` as the entry point. Choose Python 3.12 in **Advanced settings**. For Gemini questions, add `GEMINI_API_KEY` under **Secrets**. The default dashboard, what-if simulator, and built-in questions work without it.

### Cloudflare from GitHub

Cloudflare Pages serves the static frontend of a site. This application also needs a running Python process for Streamlit and DuckDB. The Cloudflare-native deployment path is **Cloudflare Containers on Workers Paid**.

1. Set up the [Cloudflare Containers starter](https://developers.cloudflare.com/containers/get-started/) with Docker running. Adapt its Dockerfile to install this project's `requirements.txt` in a Python 3.12 image and copy the app files. Use this startup command:

   ```dockerfile
   CMD ["python", "-m", "streamlit", "run", "app.py", "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true"]
   ```

2. Set the Worker container port to `8501`. Route the public URL at its root to Streamlit, including the `/_stcore` paths and the WebSocket upgrade. Exclude local credentials and virtual environments from the Docker build context.
3. Commit the Dockerfile and Worker configuration to GitHub. Connect the repository and deployment branch in [Cloudflare Workers Builds](https://developers.cloudflare.com/workers/ci-cd/builds/) and configure its root directory and deploy command to match your Worker project.
4. Open the deployed Worker URL. Verify that the charts load, the March demo returns evidence, and the What-if controls update. If you enable Gemini, pass the API key from the Worker secret to the container as an environment variable.

The Cloudflare configuration depends on your Cloudflare account and Worker setup. The repository includes the Streamlit app and its dependencies.
