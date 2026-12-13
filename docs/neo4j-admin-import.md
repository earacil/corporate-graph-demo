# neo4j-admin import with Neo4j Desktop v2

Offline bulk import: fastest way to create a database from files, with no transaction overhead. Two commands:

| Command | What it does | Database state |
|---|---|---|
| `neo4j-admin database import full` | Creates a NEW database from files | Target database does not exist (or `--overwrite-destination`), DBMS can be running only if the database is not in use; simplest is to stop the DBMS |
| `neo4j-admin database import incremental` | Adds NEW nodes and relationships to an existing database | `all`: stopped. Staged: `prepare` stopped, `build` online read-only, `merge` stopped |

It does not update existing rows: terminations/updates are applied afterwards with Cypher (`cypher/21_apply_terminations.cypher`).

## 0. One-time setup

1. **Find the DBMS folder.** In Neo4j Desktop: instance card > *Open folder* > *DBMS*. On macOS it usually looks like
   `~/Library/Application Support/neo4j-desktop/Application/Data/dbmss/dbms-<id>`. This folder contains `bin/neo4j-admin`
   and `bin/cypher-shell`.
2. **Use the operating-system terminal** (Terminal.app / iTerm); Desktop v2 has no built-in terminal.
3. **Set the variables** (adjust the id):
   ```bash
   export NEO4J_HOME="$HOME/Library/Application Support/neo4j-desktop/Application/Data/dbmss/dbms-<id>"
   "$NEO4J_HOME/bin/neo4j-admin" --version
   ```
4. **Java.** `neo4j-admin` needs the JDK the DBMS version requires (Java 21 for current releases). Desktop downloads its own JDK
   when it starts an instance, but it may not be on your `PATH`. If you get a Java error:
   ```bash
   java -version                       # needs a 21 (or the version in the Neo4j system requirements)
   export JAVA_HOME="$(/usr/libexec/java_home -v 21)"     # macOS, if you installed a JDK 21
   ```
   If you have no JDK 21, install one (for example Temurin 21) or look for the JDK Desktop downloaded under its application data folder.
5. **Licence.** Desktop bundles a free Enterprise *developer* licence for its instances. If `neo4j-admin` complains about the
   licence when you run it from the terminal, accept the evaluation terms once:
   ```bash
   "$NEO4J_HOME/bin/neo4j-admin" server license --accept-evaluation
   ```
6. **Files.** The admin files (`data/admin/`) are not committed; generate them, they are identical to `data/csv`:
   ```bash
   pip install numpy pyarrow
   python scripts/generate_data.py full --parquet
   python scripts/generate_data.py delta --parquet
   ```
   Admin format = one **header file** per type + **data files without header row**. Nodes have an extra `:LABEL` column
   (`Entity;Company` / `Entity;Person`). Relationships get their type on the command line (`--relationships=RELATED_TO=...`).

## 1. Full import (new database)

1. Stop the DBMS in Desktop.
2. Run:
   ```bash
   NEO4J_HOME="$NEO4J_HOME" ./admin/import_full.sh
   ```
   The script runs `neo4j-admin database import full corpgraph --format=block --schema=cypher/01_schema.cypher ...`:
   * `--format=block` + `--schema`: constraints and indexes are built during the import (Enterprise, block format).
   * `--overwrite-destination=true`: replaces `corpgraph` if it exists. Remove that flag for a first, safe run.
   * Bad rows (duplicate ids, missing endpoints) go to `data/admin/import.report`.
3. Start the DBMS and register the database (system database):
   ```cypher
   CREATE DATABASE corpgraph IF NOT EXISTS WAIT;
   ```
4. Check with `cypher/30_checks.cypher`: 10,000 nodes, 180,000 relationships.

### Same import from Parquet

```bash
python python/parquet_admin_import.py --neo4j-home "$NEO4J_HOME" --db corpgraph --dry-run   # prints headers + command
python python/parquet_admin_import.py --neo4j-home "$NEO4J_HOME" --db corpgraph
```
Parquet carries the types, so the header file has two rows: row 1 = Neo4j field definitions (`entity_id:ID(Ent)`, `:LABEL`,
`:START_ID(Ent)`...), row 2 = the Parquet column names. The script builds both from the file schema.

## 2. Incremental import (new nodes and relationships)

Requirements: a **uniqueness constraint** on the node key (`Entity.entity_id`, created by `cypher/01_schema.cypher`) and a
**backup** first (a failed or aborted merge stage can leave the database unusable).

```bash
NEO4J_HOME="$NEO4J_HOME" ./admin/import_incremental.sh dry-run     # validate the delta files, changes nothing
```
Then pick one:

* **All in one, database stopped** (simple, longest downtime):
  ```cypher
  STOP DATABASE corpgraph WAIT;        // system database
  ```
  ```bash
  NEO4J_HOME="$NEO4J_HOME" ./admin/import_incremental.sh all
  ```
  ```cypher
  START DATABASE corpgraph WAIT;
  ```
* **Staged** (shortest downtime): `prepare` (database stopped) > `build` (database online, read-only:
  `ALTER DATABASE corpgraph SET ACCESS READ ONLY`) > `merge` (database stopped), then
  `ALTER DATABASE corpgraph SET ACCESS READ WRITE`.

After either route:

1. `cypher/21_apply_terminations.cypher` closes the relationships that ended (updates).
2. `gds/00_degree.cypher` refreshes `degree` (nothing does it after an admin import).
3. Rebuild the GDS projections (`gds/01_project.cypher`).

Expected: 10,500 nodes, 183,000 relationships, 1,000 with `termination_evidence`.

## 3. When to use which load

| Situation | Choice |
|---|---|
| First load of a large dataset, downtime is fine | `import full` |
| Periodic batches that only add nodes/relationships, can stop the database | `import incremental` (staged to reduce downtime) |
| Small or frequent batches, updates, database must stay online | Online: `LOAD CSV` / Python driver with `IN TRANSACTIONS` |

Online loads need constraints first (MERGE without them scans the graph), moderate batch sizes (2k-10k rows) and a single
stream for relationships when hubs exist (parallel batches contend for the same locks).

## 4. Troubleshooting

| Symptom | Try |
|---|---|
| `Unable to find Java` / unsupported Java version | Set `JAVA_HOME` to a JDK 21 (see setup) |
| Licence or edition error | `neo4j-admin server license --accept-evaluation`; check the instance is Enterprise |
| `database already exists` | Add/keep `--overwrite-destination=true`, or drop the database first |
| Import stops on duplicates or missing endpoints | Read `data/admin/import.report`; for dirty data add `--skip-duplicate-nodes=true --skip-bad-relationships=true` |
| Database not visible after import | Run `CREATE DATABASE corpgraph IF NOT EXISTS WAIT;` in `system` |
| Incremental import refuses to start | Check the unique constraint on `Entity.entity_id` and that the database state matches the stage |
