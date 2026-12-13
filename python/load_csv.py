#!/usr/bin/env python3
"""
Online load from CSV with the Python driver: full (empty database) or incremental (existing database).

The CSV location is a parameter, like base_url in the Cypher scripts: a local folder or an http(s) URL.
This mirrors what a Python pre-processing step usually produces, writing through Bolt instead of neo4j-admin import.
The Cypher version (cypher/10_*.cypher, cypher/20_*.cypher) shows the same logic with LOAD CSV.

  export NEO4J_URI=bolt://localhost:7687 NEO4J_USER=neo4j NEO4J_PASSWORD=...
  python load_csv.py --mode full        --data ../data/csv --db corpgraph
  python load_csv.py --mode incremental --data ../data/csv --db corpgraph
  python load_csv.py --mode full --data https://raw.githubusercontent.com/<user>/corporate-graph-demo/main/data/csv --db corpgraph
  python load_csv.py --mode incremental --data ../data/csv --dry-run      # parse only, no database

The database must exist (cypher/00_create_database.cypher).
"""
import argparse
import csv
import io
import os
import sys
import urllib.request
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import loader_core as core  # noqa: E402

INT = {"degree", "rel_id", "role_code", "source_code", "start_epoch_day", "active"}
FLOAT = {"base_cost"}
DATE = {"incorporation_date", "start_date", "end_date"}


def convert(row):
    out = {}
    for k, v in row.items():
        if v == "":
            out[k] = None
        elif k in INT:
            out[k] = int(v)
        elif k in FLOAT:
            out[k] = float(v)
        elif k in DATE:
            out[k] = date.fromisoformat(v)
        else:
            out[k] = v
    return out


def join(base, *parts):
    """Join a local folder or an http(s) base URL with file path parts."""
    if base.startswith(("http://", "https://")):
        return "/".join([base.rstrip("/"), *parts])
    return os.path.join(base, *parts)


def open_text(location):
    if location.startswith(("http://", "https://")):
        return io.TextIOWrapper(urllib.request.urlopen(location), encoding="utf-8", newline="")
    return open(location, newline="", encoding="utf-8")


def read_batches(location, size):
    def gen():
        with open_text(location) as fh:
            batch = []
            for row in csv.DictReader(fh):
                batch.append(convert(row))
                if len(batch) == size:
                    yield batch
                    batch = []
            if batch:
                yield batch
    return gen


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--mode", choices=["full", "incremental"], required=True)
    p.add_argument("--data", default="../data/csv", help="local folder or http(s) base URL of the CSV files")
    p.add_argument("--db", default="corpgraph")
    p.add_argument("--batch", type=int, default=5000, help="rows per transaction (start with 2k-10k)")
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args()

    driver = None
    if not a.dry_run:
        from neo4j import GraphDatabase
        driver = GraphDatabase.driver(os.environ.get("NEO4J_URI", "bolt://localhost:7687"),
                                      auth=(os.environ.get("NEO4J_USER", "neo4j"), os.environ["NEO4J_PASSWORD"]))
        driver.verify_connectivity()
    run = core.Runner(driver, a.db)
    sub = ["delta"] if a.mode == "incremental" else []
    sfx = "_delta" if a.mode == "incremental" else ""
    nodes = read_batches(join(a.data, *sub, f"entities{sfx}.csv"), a.batch)
    rels = read_batches(join(a.data, *sub, f"relationships{sfx}.csv"), a.batch)
    try:
        if a.mode == "full":
            core.load_full(run, nodes, rels)
        else:
            terminations = read_batches(join(a.data, "delta", "terminations_delta.csv"), a.batch)
            core.load_incremental(run, nodes, rels, terminations, a.batch)
    finally:
        if driver:
            driver.close()
    print("Done. Next: gds/00_degree.cypher (exact degrees) and gds/01_project.cypher.")


if __name__ == "__main__":
    main()
