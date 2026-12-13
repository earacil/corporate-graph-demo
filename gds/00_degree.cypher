// Step 0: compute node degree once and store it (used by the degree penalty and by hub filters).
// Run:  cypher-shell -u neo4j -d corpgraph -f gds/00_degree.cypher
// Requires the GDS plugin (Neo4j Desktop: instance > Plugins > Graph Data Science).

// Project the whole graph as UNDIRECTED, topology only (cheap in memory). Self-references are left out.
MATCH (s:Entity)-[:RELATED_TO]->(t:Entity)
WHERE s <> t
RETURN gds.graph.project('deg', s, t, {}, {undirectedRelationshipTypes: ['*']}) AS g;

// Degree counts relationships: parallel relationships between the same two nodes count each time.
CALL gds.degree.write('deg', {writeProperty: 'degree'})
YIELD nodePropertiesWritten, preProcessingMillis, computeMillis, writeMillis;

CALL gds.graph.drop('deg') YIELD graphName;

// Pure-Cypher alternative (slower, no GDS needed; counts a self-reference twice, like the CSV degree column):
//   MATCH (n:Entity)
//   CALL (n) { SET n.degree = COUNT { (n)-[:RELATED_TO]->() } + COUNT { (n)<-[:RELATED_TO]-() } } IN TRANSACTIONS OF 10000 ROWS;
