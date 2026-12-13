// Step 1: project the in-memory graph for path finding.
//   cypher-shell -u neo4j -d corpgraph -f gds/01_project.cypher
//
// Design decisions:
//  * UNDIRECTED projection ("bidirectional"): every stored RELATED_TO can be walked in both directions.
//  * Degree penalty: Dijkstra only knows relationship weights, not node weights, so the endpoints' degree is folded
//    into the relationship weight:
//        cost = base_cost + alpha * ( ln(1 + degree(source)) + ln(1 + degree(target)) )
//    A hop through a hub costs more than a hop between two small nodes. alpha can change on every run.
//    Lower cost = better path (it is a distance). Do NOT use cost as a weight for Louvain (there higher = stronger).
//  * Filters by source / role / date are numeric on purpose: GDS keeps only numeric relationship properties.
//    That is why relationships carry source_code, role_code, start_epoch_day and active (1/0) next to the text versions.
//  * Relationship IDs and text properties are NOT available inside GDS: evidence is recovered in Cypher (03).
//  * Self-references are excluded (s <> t): they are noise in the data.
:param alpha => 0.5

// 1a) Penalised graph
MATCH (s:Entity)-[r:RELATED_TO]->(t:Entity)
WHERE s <> t
RETURN gds.graph.project(
  'graph_penalised', s, t,
  {
    relationshipProperties: {
      cost: r.base_cost + $alpha * (log(1 + coalesce(s.degree, 0)) + log(1 + coalesce(t.degree, 0))),
      base_cost: r.base_cost,
      start_epoch_day: r.start_epoch_day,
      source_code: r.source_code,
      role_code: r.role_code,
      active: r.active
    }
  },
  {undirectedRelationshipTypes: ['*']}
) AS g;

// 1b) Same topology with the plain weight, to show the effect of the penalty (demo and tuning).
MATCH (s:Entity)-[r:RELATED_TO]->(t:Entity)
WHERE s <> t
RETURN gds.graph.project(
  'graph_plain', s, t,
  {relationshipProperties: {cost: r.base_cost, start_epoch_day: r.start_epoch_day, source_code: r.source_code,
                            role_code: r.role_code, active: r.active}},
  {undirectedRelationshipTypes: ['*']}
) AS g;

// 1c) Check what is in the catalog and how much memory it takes.
CALL gds.graph.list() YIELD graphName, nodeCount, relationshipCount, memoryUsage, sizeInBytes
RETURN graphName, nodeCount, relationshipCount, memoryUsage, sizeInBytes;

// Housekeeping: CALL gds.graph.drop('graph_penalised'); CALL gds.graph.drop('graph_plain');
// Projections live in the JVM heap and disappear on restart: script this step in your pipeline.
