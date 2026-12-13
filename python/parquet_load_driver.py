#!/usr/bin/env python3
"""
EXAMPLE (Parquet): online load with the Python driver, full or incremental.

Same logic and queries as load_csv.py (they live in loader_core.py). The only difference is the reader:
Parquet carries its own types, so there is nothing to convert: dates arrive as datetime.date, missing
values as None, and the driver maps them to Neo4j types. Rows are streamed in batches (iter_batches), so
files larger than memory are fine.

  pip install pyarrow neo4j
  python parquet_load_driver.py --mode full        --data ../data/parquet --db corpgraph
  python parquet_load_driver.py --mode incremental --data ../data/parquet --db corpgraph
  python parquet_load_driver.py --mode incremental --data ../data/parquet --dry-run

Generate the Parquet files with:  python ../scripts/generate_data.py full --parquet  (then delta --parquet)
"""
import argparse
import os
import sys

import pyarrow.parquet as pq

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import loader_core as core  # noqa: E402


def read_batches(path, size):
    def gen():
        for rb in pq.ParquetFile(path).iter_batches(batch_size=size):
            yield rb.to_pylist()          # list of dicts; NULL -> None, DATE -> datetime.date
    return gen


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--mode", choices=["full", "incremental"], required=True)
    p.add_argument("--data", default="../data/parquet")
    p.add_argument("--db", default="corpgraph")
    p.add_argument("--batch", type=int, default=5000)
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args()

    driver = None
    if not a.dry_run:
        from neo4j import GraphDatabase
        driver = GraphDatabase.driver(os.environ.get("NEO4J_URI", "bolt://localhost:7687"),
                                      auth=(os.environ.get("NEO4J_USER", "neo4j"), os.environ["NEO4J_PASSWORD"]))
        driver.verify_connectivity()
    run = core.Runner(driver, a.db)
    d = os.path.join(a.data, "delta") if a.mode == "incremental" else a.data
    sfx = "_delta" if a.mode == "incremental" else ""
    # The Parquet node file has an extra `label` column (used by neo4j-admin). The queries ignore it.
    nodes = read_batches(os.path.join(d, f"entities{sfx}.parquet"), a.batch)
    rels = read_batches(os.path.join(d, f"relationships{sfx}.parquet"), a.batch)
    try:
        if a.mode == "full":
            core.load_full(run, nodes, rels)
        else:
            terminations = read_batches(os.path.join(d, "terminations_delta.parquet"), a.batch)
            core.load_incremental(run, nodes, rels, terminations, a.batch)
    finally:
        if driver:
            driver.close()


if __name__ == "__main__":
    main()
