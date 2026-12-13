// Known noise in the data: self-references (a node related to itself).
// Count first, delete in batches. Always back up before deleting.
MATCH (n:Entity)-[r:RELATED_TO]->(n) RETURN count(r) AS self_references;

MATCH (n:Entity)-[r:RELATED_TO]->(n)
CALL (r) { DELETE r } IN TRANSACTIONS OF 10000 ROWS;
// Alternative without deleting: keep them and exclude them with WHERE s <> t in the projection (as 01_project.cypher does).
