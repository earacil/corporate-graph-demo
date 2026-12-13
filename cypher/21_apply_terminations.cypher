// Apply the terminations (updates of existing relationships) AFTER a neo4j-admin incremental import.
// neo4j-admin incremental import adds new nodes and relationships; closing relationships that already exist is
// done online with Cypher. Same statement as step 3 of cypher/20_load_incremental_online.cypher.
//   ./bin/cypher-shell -u neo4j -d corpgraph -f cypher/21_apply_terminations.cypher
// Afterwards refresh the degree: gds/00_degree.cypher (nothing refreshes it after an admin import).

:param base_url => 'https://raw.githubusercontent.com/<user>/corporate-graph-demo/main/data/csv'

LOAD CSV WITH HEADERS FROM $base_url + '/delta/terminations_delta.csv' AS row
CALL (row) {
  MATCH ()-[r:RELATED_TO {rel_id: toInteger(row.rel_id)}]->()
  SET r.end_date = date(row.end_date), r.active = 0, r.termination_evidence = row.evidence_ref
} IN TRANSACTIONS OF 5000 ROWS;
