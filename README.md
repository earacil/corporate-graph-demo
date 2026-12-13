# Corporate graph demo: bulk loads and GDS paths on Neo4j Enterprise

A self-contained demo with synthetic, BORME-like corporate registry data (people and companies linked by appointments and
ownership). It shows how to:

* load a graph **in full** and **incrementally**, online (`LOAD CSV` / Python driver) and offline (`neo4j-admin import`);
* run weighted **shortest paths** with GDS that avoid hub nodes (degree penalty), filter by source/role/date, and recover the
  evidence behind every hop;
* run **communities and components** (WCC, Louvain) on the same data.

All names, tax IDs and numbers are generated; resemblance to real people or companies is coincidental.
Target: Neo4j Enterprise Edition (Neo4j Desktop v2 includes a developer licence) with the GDS plugin.

## Data model

```
(:Entity:Person|Company)-[:RELATED_TO]->(:Entity:Company)
```

| Node property | Notes |
|---|---|
| `entity_id` | Unique key (`E000000001`) |
| `name`, `kind` (`PERSON`/`COMPANY`) | |
| `tax_id`, `legal_form`, `province`, `incorporation_date` | Companies only |
| `degree` | Number of relationships (out + in). Used by the degree penalty |

| Relationship property | Notes |
|---|---|
| `rel_id` | Unique key, makes loads idempotent |
| `role`, `role_code` | Appointment type (Spanish registry terms) and its numeric code |
| `source`, `source_code` | `BORME` (1) or `INTERNAL_REGISTRY` (2) |
| `start_date`, `start_epoch_day`, `end_date`, `active` | Dates; `active` is 1/0 |
| `base_cost` | Lower = stronger link (by role) |
| `evidence_ref` | Where the fact comes from; `termination_evidence` is added when a relationship ends |

One relationship type with properties (instead of one type per role) keeps the model small; the numeric `*_code` columns exist
because GDS projections keep only numeric properties.

## Layout

```
data/csv/           Files for LOAD CSV and the Python loader (committed). data/csv/delta = the incremental batch
data/parquet/       Same data as Parquet (committed)
data/admin/         neo4j-admin format (NOT committed, regenerate: see docs/neo4j-admin-import.md)
cypher/             00 create database | 01 schema | 10 full load | 20 incremental load | 21 terminations | 30 checks
gds/                00 degree | 01 projections | 02 paths | 03 filters + evidence | 04 communities | 05 refresh | 06 cleanup
python/             load_csv.py, parquet_load_driver.py (driver loaders), parquet_admin_import.py
admin/              import_full.sh, import_incremental.sh
scripts/            generate_data.py (deterministic, seed 42)
docs/               neo4j-admin-import.md (step by step for Neo4j Desktop v2)
```

## Quick start (Neo4j Desktop v2)

1. Create an instance, install the **Graph Data Science** plugin, start it.
2. Create the database: run `cypher/00_create_database.cypher` against `system`.
3. Tell the scripts where the CSV files are. One parameter, `base_url`:
   ```
   :param base_url => 'https://raw.githubusercontent.com/<user>/corporate-graph-demo/main/data/csv'
   ```
   For local files, copy `data/csv` to `<DBMS folder>/import/corporate-graph/csv` and use `'file:///corporate-graph/csv'`.
   (Use the *raw* URL, not the `github.com/.../blob/...` page. The `:param` line at the top of each script is the one to edit.)
4. Full load:
   ```bash
   cd "<DBMS folder>"      # Desktop: instance card > Open folder > DBMS
   ./bin/cypher-shell -u neo4j -d corpgraph -f /path/to/corporate-graph-demo/cypher/10_load_full_online.cypher
   ./bin/cypher-shell -u neo4j -d corpgraph -f /path/to/corporate-graph-demo/cypher/30_checks.cypher
   ```
   In Neo4j Browser put `:auto` before each `CALL { } IN TRANSACTIONS` instead.
5. Incremental load (`cypher/20_load_incremental_online.cypher`) and checks again.
6. GDS: run `gds/00_degree.cypher`, then `01` to `04`.

The Python loaders take the same location: `python python/load_csv.py --mode full --data <folder or https URL> --db corpgraph`
(`NEO4J_PASSWORD` in the environment).

## Expected values (default dataset)

| | Nodes | Relationships | Notes |
|---|---|---|---|
| After the full load | 10,000 (4,034 companies, 5,966 persons) | 180,000 | 135k active, 435 self-references (noise) |
| After the incremental load | 10,500 | 183,000 | +500 nodes, +3,000 relationships, 1,000 terminations |

Degree penalty: `cost = base_cost + alpha * (ln(1+degree(a)) + ln(1+degree(b)))`, alpha = 0.5.
Example pair `E000000365` (Sergio Rubio Ramos) to `E000000416` (Capital Levante S.L.), computed offline with networkx
on this CSV: the plain cost goes through a company with degree 5,344 (2 hops); the penalised cost goes through one with
degree 50 (also 2 hops). Over 400 random pairs, the average degree of intermediate nodes drops from about 1,870 to about 520
at almost the same number of hops (2.8).

## Regenerate the data

```bash
pip install numpy pyarrow
python scripts/generate_data.py full --nodes 10000 --parquet
python scripts/generate_data.py delta --parquet
```
Bigger or more skewed graphs: `--nodes 100000 --avg-rels 20 --skew 3.5`. Same seed, same files.
