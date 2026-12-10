# MongoDB Indexing and Query Performance

Research project: Evaluating Indexing Strategies to Improve MongoDB Query Performance in E-Commerce Systems (SEG2102).

## Experiment

Three synthetic order collections (10,000, 100,000 and 500,000 documents) are compared using the default `_id` index only, a single-field `customer_id` index, and a compound `(customer_id, order_status, order_date descending)` index. Q1 filters by customer 1451; Q2 adds Completed status; Q3 adds descending date sorting; Q4 filters by status alone. The generator uses seed 42. No real customer data is included.

## Reproduce

Use a dedicated local MongoDB 8.0 test instance, running at localhost:27017. The script creates collections in `ecommerce_research`, builds and drops secondary indexes on those newly created collections, and inserts and removes test records. Do not run against production. It leaves generated collections on disk.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python benchmark.py          # small pilot
python benchmark.py --full   # full experiment
python analyze.py
```

Recorded environment: Apple M4, 16 GB RAM, macOS 15.7.7, Python 3.13.7, MongoDB 8.0.40, PyMongo 4.20.2. New runs generate unique output directories; timings vary by environment. The analysis script defaults to the archived full run; pass another results directory as its first argument to analyze a new run.

## Archived evidence

`results/full_9d54aeb6/` contains 1,080 query measurements, 27 index overhead records (18 actual secondary-index builds and nine baseline records), 45 insertion measurements, 36 explain plans and environment metadata. `benchmark.py` is the original full-run implementation. `analyze.py` is a supplementary script for regenerating descriptive statistics and latency graphs. `evidence/` contains cropped Compass screenshots.

Client latency includes cursor retrieval and decoding; server explain execution time is recorded separately. At 500K documents, mean Q3 client latency was 107.957 ms without a secondary index and 0.832 ms with the compound index. This is a local synthetic benchmark, not a production or concurrent-workload evaluation.

## Supplementary experiments

With the same virtual environment active and the dedicated local MongoDB instance running, ensure `mongod` is available on PATH (required for the isolated security tests). Run from the repository root:

```bash
python supplementary_benchmark.py --pilot  # 10K documents, 3 measured repetitions
python supplementary_benchmark.py          # full run, 30 measured repetitions
```

The full run compares four index configurations for Q4, repeats insertion tests for the three original configurations, and checks read-only authorization and schema validation on a temporary local authenticated server. It creates a separate `ecommerce_supplement_<run>` database and writes results to `supplement_<run>/` beside the script. Generated benchmark collections remain on disk. Use only a dedicated test instance.

The archived full supplementary run is in `results/supplement_e3897c17/`, containing:

- `q4_results.csv` and `q4_summary.csv`: 360 query measurements and descriptive statistics.
- `write_results.csv` and `write_summary.csv`: 270 insertion measurements and descriptive statistics.
- `index_overhead.csv`: nine secondary-index builds and three baseline records.
- `security_results.csv`: four functional authorization and validation checks.
- `environment.json` and 12 Q4 explain-plan JSON files.

Check `security_results.csv` for actual outcomes; if security setup fails, the script writes `security_error.txt`. New run timings may differ from the archived results.
