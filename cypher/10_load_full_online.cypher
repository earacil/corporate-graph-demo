// FULL load, online, from CSV with LOAD CSV + CALL { } IN TRANSACTIONS. Target: an EMPTY database.
//
// Where are the CSV files? One parameter says it: base_url. Pick ONE of these lines (see "Run it" below).
//   GitHub (raw files, not the github.com/.../blob page):
//     :param base_url => 'https://raw.githubusercontent.com/<user>/corporate-graph-demo/main/data/csv'
//   Local folder (copy data/csv to <DBMS folder>/import/corporate-graph/csv first):
//     :param base_url => 'file:///corporate-graph/csv'
//
// Run it
//   1. Create the database (system database):   cypher/00_create_database.cypher
//   2. cypher-shell, from the DBMS bin folder:  ./bin/cypher-shell -u neo4j -d corpgraph -f /path/to/cypher/10_load_full_online.cypher
//      (the ":param" line below is read by cypher-shell. In Neo4j Browser use ":auto" before each CALL { } IN TRANSACTIONS,
//       and in Query / Workspace set the parameter with ":param base_url => '...'" before running the statements.)
//
// Order matters for speed: nodes -> node constraint -> relationships -> rest of the schema.
// Plain CREATE (no MERGE) because the database is empty. Run it once only.

:param base_url => 'https://raw.githubusercontent.com/<user>/corporate-graph-demo/main/data/csv'

// 1a) Companies. Entity is the common label, Company / Person is the specific one.
//     Empty CSV cells are turned into null with CASE ... WHEN '' (a null property is simply not stored).
LOAD CSV WITH HEADERS FROM $base_url + '/entities.csv' AS row
WITH row WHERE row.kind = 'COMPANY'
CALL (row) {
  CREATE (n:Entity:Company {
    entity_id: row.entity_id, name: row.name, kind: row.kind, degree: toInteger(row.degree),
    tax_id: row.tax_id, legal_form: row.legal_form, province: row.province,
    incorporation_date: CASE row.incorporation_date WHEN '' THEN null ELSE date(row.incorporation_date) END
  })
} IN TRANSACTIONS OF 10000 ROWS;

// 1b) Persons
LOAD CSV WITH HEADERS FROM $base_url + '/entities.csv' AS row
WITH row WHERE row.kind = 'PERSON'
CALL (row) {
  CREATE (n:Entity:Person {entity_id: row.entity_id, name: row.name, kind: row.kind, degree: toInteger(row.degree)})
} IN TRANSACTIONS OF 10000 ROWS;

// 2) Node constraint (it also gives the index that step 3 needs to find nodes by entity_id)
CREATE CONSTRAINT entity_id_unique IF NOT EXISTS FOR (n:Entity) REQUIRE n.entity_id IS UNIQUE;
CALL db.awaitIndexes(300);

// 3) Relationships. Single stream on purpose: many rows touch the same hub node, and parallel batches would fight
//    for that node's locks (deadlocks, retries). Typed values: dates, integers and floats are converted here.
LOAD CSV WITH HEADERS FROM $base_url + '/relationships.csv' AS row
CALL (row) {
  MATCH (a:Entity {entity_id: row.start_id})
  MATCH (b:Entity {entity_id: row.end_id})
  CREATE (a)-[:RELATED_TO {
    rel_id: toInteger(row.rel_id), role: row.role, role_code: toInteger(row.role_code),
    source: row.source, source_code: toInteger(row.source_code),
    start_date: date(row.start_date), start_epoch_day: toInteger(row.start_epoch_day),
    end_date: CASE row.end_date WHEN '' THEN null ELSE date(row.end_date) END,
    active: toInteger(row.active), base_cost: toFloat(row.base_cost), evidence_ref: row.evidence_ref
  }]->(b)
} IN TRANSACTIONS OF 10000 ROWS;

// 4) Rest of the schema, after the load (cheaper than maintaining it row by row during the load)
CREATE CONSTRAINT related_to_rel_id_unique IF NOT EXISTS FOR ()-[r:RELATED_TO]-() REQUIRE r.rel_id IS UNIQUE;
CREATE INDEX related_to_start_date IF NOT EXISTS FOR ()-[r:RELATED_TO]-() ON (r.start_date);
CREATE INDEX related_to_source IF NOT EXISTS FOR ()-[r:RELATED_TO]-() ON (r.source);
CREATE INDEX entity_degree IF NOT EXISTS FOR (n:Entity) ON (n.degree);
CALL db.awaitIndexes(300);

// Expected with the default dataset: 10,000 nodes and 180,000 relationships (see cypher/30_checks.cypher)
