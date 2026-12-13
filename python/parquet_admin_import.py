#!/usr/bin/env python3
"""
EXAMPLE (Parquet): build the headers and launch `neo4j-admin database import full` from Parquet files.

Why this script exists: with Parquet the TYPES come from the file schema, but Neo4j still has to be told which
column is the node ID, the labels and the start/end of each relationship. That is done with a two-row
"name mapping" header file: row 1 = Neo4j field definitions, row 2 = the Parquet column names.
This script derives both rows from the Parquet schema, writes the header files, and runs (or just prints)
the import command.

  # print the command and write the headers, do not run anything
  python parquet_admin_import.py --neo4j-home "/path/to/dbms-xxxx" --db corpgraph --dry-run
  # run it (the DBMS must be STOPPED)
  python parquet_admin_import.py --neo4j-home "/path/to/dbms-xxxx" --db corpgraph

Notes
  * Same neo4j-admin as the server: use the one inside the DBMS folder (Neo4j Desktop: instance card > Open folder > DBMS).
  * Parquet is a full-import input here. The incremental page of the manual documents CSV; check Parquet support
    for incremental before relying on it.
  * Not supported with Parquet: --delimiter, --quote, --multiline-fields, --trim-strings, --ignore-extra-columns,
    --input-encoding, --auto-skip-subsequent-headers.
"""
import argparse
import csv
import os
import shlex
import subprocess
import sys

import pyarrow.parquet as pq

ID_GROUP = "Ent"


def header_rows(columns, mapping):
    """mapping: parquet column -> Neo4j field definition. Others keep their own name and Parquet type."""
    return [[mapping.get(c, c) for c in columns], list(columns)]


def write_header(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        csv.writer(fh).writerows(rows)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--neo4j-home", required=True, help="DBMS folder that contains bin/neo4j-admin")
    p.add_argument("--db", default="corpgraph")
    p.add_argument("--data", default=os.path.join(os.path.dirname(__file__), "..", "data", "parquet"))
    p.add_argument("--schema", default=os.path.join(os.path.dirname(__file__), "..", "cypher", "01_schema.cypher"))
    p.add_argument("--no-block", action="store_true", help="do not force --format=block (then --schema is not allowed)")
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args()

    data = os.path.abspath(a.data)
    ents, rels = os.path.join(data, "entities.parquet"), os.path.join(data, "relationships.parquet")
    for f in (ents, rels):
        if not os.path.exists(f):
            sys.exit(f"missing {f}. Run: python scripts/generate_data.py full --parquet")

    # Node file: `entity_id` is the ID (group Ent), `label` holds "Entity;Company" / "Entity;Person".
    ent_cols = pq.ParquetFile(ents).schema_arrow.names
    ent_hdr = os.path.join(data, "entities-header.csv")
    write_header(ent_hdr, header_rows(ent_cols, {"entity_id": f"entity_id:ID({ID_GROUP})", "label": ":LABEL"}))
    # Relationship file: start_id/end_id reference the same ID group. The type comes from --relationships=RELATED_TO=...
    rel_cols = pq.ParquetFile(rels).schema_arrow.names
    rel_hdr = os.path.join(data, "relationships-header.csv")
    write_header(rel_hdr, header_rows(rel_cols, {"start_id": f":START_ID({ID_GROUP})", "end_id": f":END_ID({ID_GROUP})"}))
    print(f"headers written:\n  {ent_hdr}\n  {rel_hdr}")

    admin = os.path.join(a.neo4j_home, "bin", "neo4j-admin")
    cmd = [admin, "database", "import", "full", a.db,
           "--input-type=parquet", "--overwrite-destination=true",
           f"--nodes={ent_hdr},{ents}",
           f"--relationships=RELATED_TO={rel_hdr},{rels}"]
    if not a.no_block:
        cmd += ["--format=block", f"--schema={os.path.abspath(a.schema)}"]
    print("\ncommand:\n  " + " \\\n    ".join(shlex.quote(c) for c in cmd))
    if a.dry_run:
        return
    subprocess.run(cmd, check=True)
    print(f"\nImport finished. Start the DBMS, then in the system database:  CREATE DATABASE {a.db} IF NOT EXISTS WAIT;")


if __name__ == "__main__":
    main()
