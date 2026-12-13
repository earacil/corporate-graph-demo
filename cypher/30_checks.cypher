// Quick checks after any load. Expected values refer to the default dataset (10,000 nodes, seed 42).
MATCH (n:Entity) RETURN count(n) AS nodes;                     // full: 10,000   | after delta: 10,500
MATCH (n:Company) RETURN count(n) AS companies;                // full: 4,034
MATCH (n:Person) RETURN count(n) AS persons;                   // full: 5,966
MATCH ()-[r:RELATED_TO]->() RETURN count(r) AS relationships, sum(r.active) AS active;
                                                               // full: 180,000  | after delta: 183,000
MATCH ()-[r:RELATED_TO]->() WHERE r.start_date >= date('2026-12-01') RETURN count(r) AS new_last_week;   // delta: 3,000
MATCH ()-[r:RELATED_TO]->() WHERE r.termination_evidence IS NOT NULL RETURN count(r) AS terminations;    // delta: 1,000 (online route)
MATCH (n:Entity) RETURN n.entity_id, n.name, n.degree ORDER BY n.degree DESC LIMIT 5;                    // hubs
MATCH (a)-[r:RELATED_TO]->(a) RETURN count(r) AS self_references;                                        // known noise
// The stored degree must match the real one (after a full load; after a delta only the touched nodes are refreshed)
MATCH (n:Entity) WITH n, COUNT { (n)-[:RELATED_TO]->() } + COUNT { (n)<-[:RELATED_TO]-() } AS real
RETURN count(CASE WHEN n.degree <> real THEN 1 END) AS degree_mismatches;                                // 0
SHOW CONSTRAINTS YIELD name, type, entityType, labelsOrTypes, properties;
SHOW INDEXES YIELD name, type, state, labelsOrTypes, properties;
