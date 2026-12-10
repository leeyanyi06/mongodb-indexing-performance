"""Regenerate descriptive statistics and latency plots from recorded CSVs."""
import csv
import sys
from collections import defaultdict
from pathlib import Path
from statistics import mean, median, stdev
import matplotlib.pyplot as plt

root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / 'results/full_9d54aeb6'
out = root / 'analysis'
out.mkdir(exist_ok=True)
groups = defaultdict(list)
with (root / 'query_results.csv').open() as f:
    for row in csv.DictReader(f):
        groups[int(row['size']), row['strategy'], row['query']].append(float(row['client_ms']))
with (out / 'query_summary.csv').open('w', newline='') as f:
    w = csv.writer(f)
    w.writerow(['size', 'strategy', 'query', 'n', 'mean_ms', 'median_ms', 'sd_ms'])
    for (size, strategy, query), vals in sorted(groups.items()):
        w.writerow([size, strategy, query, len(vals), mean(vals), median(vals), stdev(vals) if len(vals)>1 else 0])
for query in sorted({k[2] for k in groups}):
    fig, ax = plt.subplots()
    for strategy in ['None', 'Single', 'Compound']:
        sizes = sorted(k[0] for k in groups if k[1:] == (strategy, query))
        vals = [groups[s, strategy, query] for s in sizes]
        ax.errorbar([f'{s//1000}K' for s in sizes], [mean(v) for v in vals], yerr=[stdev(v) if len(v)>1 else 0 for v in vals], marker='o', label=strategy)
    ax.set(xlabel='Documents', ylabel='Client latency (ms)', title=query+' mean latency (±1 SD)')
    if query in {"Q1", "Q2", "Q3"}:
        ax.set_yscale("log")
        ax.set_ylabel("Client latency (ms, log scale)")
    ax.legend(); fig.tight_layout(); fig.savefig(out / f'{query}.png', dpi=180); plt.close(fig)
