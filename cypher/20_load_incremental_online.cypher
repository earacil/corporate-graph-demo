// INCREMENTAL load, online: "the latest weekly bulletin" on top of the graph loaded before.
// Three kinds of change: new nodes, new relationships, and terminations that UPDATE existing relationships.
//
// Same base_url as the full load; the delta files live in <base_url>/delta/
//   GitHub:  :param base_url => 'https://raw.githubusercontent.com/<user>/corporate-graph-demo/main/data/csv'
//   Local:   :param base_url => 'file:///corporate-graph/csv'     (data/csv/delta copied to <DBMS folder>/import/corporate-graph/csv/delta)
//   ./bin/cypher-shell -u neo4j -d corpgraph -f /path/to/cypher/20_load_incremental_online.cypher
//
// Idempotent: MERGE on entity_id and rel_id. Running it twice leaves the graph unchanged.
// Needs the constraints from cypher/01_schema.cypher (without them every MERGE scans the whole graph).

:param base_url => 'https://raw.githubusercontent.com/<user>/corporate-graph-demo/main/data/csv'

// 1a) New companies (distinct ids per row: safe to run in parallel batches)
LOAD CSV WITH HEADERS FROM $base_url + '/delta/entities_delta.csv' AS row
WITH row WHERE row.kind = 'COMPANY'
CALL (row) {
  MERGE (n:Entity {entity_id: row.entity_id})
    ON CREATE SET n:Company, n.name = row.name, n.kind = row.kind, n.degree = 0,
                  n.tax_id = row.tax_id, n.legal_form = row.legal_form, n.province = row.province,
                  n.incorporation_date = CASE row.incorporation_date WHEN '' THEN null ELSE date(row.incorporation_date) END
} IN 4 CONCURRENT TRANSACTIONS OF 5000 ROWS;

// 1b) New persons
LOAD CSV WITH HEADERS FROM $base_url + '/delta/entities_delta.csv' AS row
WITH row WHERE row.kind = 'PERSON'
CALL (row) {
  MERGE (n:Entity {entity_id: row.entity_id})
    ON CREATE SET n:Person, n.name = row.name, n.kind = row.kind, n.degree = 0
} IN 4 CONCURRENT TRANSACTIONS OF 5000 ROWS;

// 2) New relationships. Single stream: new links touch old hubs, so parallel batches would contend for locks.
LOAD CSV WITH HEADERS FROM $base_url + '/delta/relationships_delta.csv' AS row
CALL (row) {
  MATCH (a:Entity {entity_id: row.start_id})
  MATCH (b:Entity {entity_id: row.end_id})
  MERGE (a)-[r:RELATED_TO {rel_id: toInteger(row.rel_id)}]->(b)
    ON CREATE SET r.role = row.role, r.role_code = toInteger(row.role_code),
                  r.source = row.source, r.source_code = toInteger(row.source_code),
                  r.start_date = date(row.start_date), r.start_epoch_day = toInteger(row.start_epoch_day),
                  r.end_date = CASE row.end_date WHEN '' THEN null ELSE date(row.end_date) END,
                  r.active = toInteger(row.active), r.base_cost = toFloat(row.base_cost),
                  r.evidence_ref = row.evidence_ref
} IN TRANSACTIONS OF 5000 ROWS;

// 3) Terminations: close relationships that were loaded before. This is an UPDATE, not an insert.
//    The directed pattern matters: an undirected one would find each relationship twice.
LOAD CSV WITH HEADERS FROM $base_url + '/delta/terminations_delta.csv' AS row
CALL (row) {
  MATCH ()-[r:RELATED_TO {rel_id: toInteger(row.rel_id)}]->()
  SET r.end_date = date(row.end_date), r.active = 0, r.termination_evidence = row.evidence_ref
} IN TRANSACTIONS OF 5000 ROWS;

// 4) Refresh degree, only for the nodes touched by the new relationships (not the whole graph).
//    Out-degree plus in-degree: a self-reference counts twice, same rule as the generator and the CSV.
//    For exact degrees on the whole graph use gds/00_degree.cypher.
LOAD CSV WITH HEADERS FROM $base_url + '/delta/relationships_delta.csv' AS row
WITH collect(DISTINCT row.start_id) + collect(DISTINCT row.end_id) AS ids
UNWIND ids AS id
WITH DISTINCT id
CALL (id) {
  MATCH (n:Entity {entity_id: id})
  SET n.degree = COUNT { (n)-[:RELATED_TO]->() } + COUNT { (n)<-[:RELATED_TO]-() }
} IN TRANSACTIONS OF 5000 ROWS;

// Expected after the default delta: 10,500 nodes, 183,000 relationships, 1,000 with termination_evidence.
