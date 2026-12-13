"""
Shared logic for the online loaders (the CSV and Parquet readers sit on top of this).

Two modes
  full         Empty database. CREATE (fastest). Order: nodes -> node constraint -> relationships -> rest of schema.
               Not idempotent: running it twice duplicates data (the constraints would stop the second run).
  incremental  Existing database. MERGE nodes and relationships on their stable keys (entity_id, rel_id),
               apply terminations (updates of existing relationships), then refresh the degree of the touched nodes.
               Idempotent: re-running the same delta changes nothing.

Rows are plain dicts: dates are datetime.date, empty values are None, numbers are int/float.
The queries mirror cypher/10_load_full_online.cypher and cypher/20_load_incremental_online.cypher.
"""
import time

SCHEMA_NODE = [
    "CREATE CONSTRAINT entity_id_unique IF NOT EXISTS FOR (n:Entity) REQUIRE n.entity_id IS UNIQUE",
]
SCHEMA_REST = [
    "CREATE CONSTRAINT related_to_rel_id_unique IF NOT EXISTS FOR ()-[r:RELATED_TO]-() REQUIRE r.rel_id IS UNIQUE",
    "CREATE INDEX related_to_start_date IF NOT EXISTS FOR ()-[r:RELATED_TO]-() ON (r.start_date)",
    "CREATE INDEX related_to_source IF NOT EXISTS FOR ()-[r:RELATED_TO]-() ON (r.source)",
    "CREATE INDEX entity_degree IF NOT EXISTS FOR (n:Entity) ON (n.degree)",
]

LABELS = """
FOREACH (_ IN CASE WHEN row.kind = 'COMPANY' THEN [1] ELSE [] END | SET n:Company)
FOREACH (_ IN CASE WHEN row.kind = 'PERSON' THEN [1] ELSE [] END | SET n:Person)
"""
NODE_PROPS = "{.name, .kind, .degree, .tax_id, .legal_form, .province, .incorporation_date}"
REL_PROPS = ("{.role, .role_code, .source, .source_code, .start_date, .start_epoch_day, .end_date, .active, "
             ".base_cost, .evidence_ref}")

# FULL: plain CREATE. A null in the map simply means "no property".
Q_NODES_FULL = f"""
UNWIND $rows AS row
CREATE (n:Entity {{entity_id: row.entity_id}})
SET n += row {NODE_PROPS}
{LABELS}"""
Q_RELS_FULL = f"""
UNWIND $rows AS row
MATCH (a:Entity {{entity_id: row.start_id}})
MATCH (b:Entity {{entity_id: row.end_id}})
CREATE (a)-[r:RELATED_TO {{rel_id: row.rel_id}}]->(b)
SET r += row {REL_PROPS}"""

# INCREMENTAL: MERGE on the stable keys.
Q_NODES_INC = f"""
UNWIND $rows AS row
MERGE (n:Entity {{entity_id: row.entity_id}})
  ON CREATE SET n += row {NODE_PROPS}
{LABELS}"""
Q_RELS_INC = f"""
UNWIND $rows AS row
MATCH (a:Entity {{entity_id: row.start_id}})
MATCH (b:Entity {{entity_id: row.end_id}})
MERGE (a)-[r:RELATED_TO {{rel_id: row.rel_id}}]->(b)
  ON CREATE SET r += row {REL_PROPS}"""

# Terminations close existing relationships: an UPDATE, not an insert.
Q_TERMINATIONS = """
UNWIND $rows AS row
MATCH ()-[r:RELATED_TO {rel_id: row.rel_id}]->()
SET r.end_date = row.end_date, r.active = 0, r.termination_evidence = row.evidence_ref"""

# New relationships change the degree of the nodes they touch (including old hubs). Out-degree + in-degree.
Q_DEGREE = """
UNWIND $ids AS id
MATCH (n:Entity {entity_id: id})
SET n.degree = COUNT { (n)-[:RELATED_TO]->() } + COUNT { (n)<-[:RELATED_TO]-() }"""


def chunks(seq, size):
    for i in range(0, len(seq), size):
        yield seq[i:i + size]


class Runner:
    """Runs statements through the driver, or just counts rows when driver is None (--dry-run)."""

    def __init__(self, driver, db):
        self.driver, self.db = driver, db

    def schema(self, statements):
        for s in statements:
            print("  schema:", s[:90])
            if self.driver:
                self.driver.execute_query(s, database_=self.db)
        if self.driver:
            self.driver.execute_query("CALL db.awaitIndexes(300)", database_=self.db)

    def batches(self, label, query, batch_iter):
        total, t0 = 0, time.time()
        session = self.driver.session(database=self.db) if self.driver else None
        try:
            for rows in batch_iter:
                if session:
                    # execute_write retries transient errors (deadlocks, leader switches)
                    session.execute_write(lambda tx, rows=rows: tx.run(query, rows=rows).consume())
                total += len(rows)
                print(f"\r  {label}: {total:,} rows ({total / max(time.time() - t0, 1e-9):,.0f} rows/s)",
                      end="", flush=True)
        finally:
            if session:
                session.close()
        print()
        return total

    def ids(self, label, ids, size):
        done = 0
        session = self.driver.session(database=self.db) if self.driver else None
        try:
            for part in chunks(ids, size):
                if session:
                    session.execute_write(lambda tx, part=part: tx.run(Q_DEGREE, ids=part).consume())
                done += len(part)
        finally:
            if session:
                session.close()
        print(f"  {label}: {done:,} nodes")


def load_full(run, nodes, rels):
    """nodes / rels: callables returning an iterator of row batches (lists of dicts)."""
    print("FULL load (CREATE)")
    run.batches("nodes", Q_NODES_FULL, nodes())
    run.schema(SCHEMA_NODE)                    # needed so the MATCH by entity_id in the next step is an index seek
    run.batches("relationships", Q_RELS_FULL, rels())
    run.schema(SCHEMA_REST)                    # created after the load: faster than maintaining them during it


def load_incremental(run, nodes, rels, terminations, batch):
    print("INCREMENTAL load (MERGE)")
    run.schema(SCHEMA_NODE + SCHEMA_REST)      # no-op if they already exist; MERGE needs them
    run.batches("nodes", Q_NODES_INC, nodes())
    touched = set()

    def rels_and_track():
        for rows in rels():
            touched.update(r["start_id"] for r in rows)
            touched.update(r["end_id"] for r in rows)
            yield rows

    run.batches("relationships", Q_RELS_INC, rels_and_track())
    if terminations:
        run.batches("terminations (updates)", Q_TERMINATIONS, terminations())
    run.ids("degree refreshed", sorted(touched), batch)
