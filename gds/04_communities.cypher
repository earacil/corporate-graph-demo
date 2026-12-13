// Step 4: community detection and components on the same projection.
// Use the graph without hubs: very high-degree nodes glue unrelated communities together.
// Louvain / WCC run UNWEIGHTED here: our cost is a distance (lower = closer), the opposite of Louvain's "strength".
// concurrency > 4 requires the GDS Enterprise licence (gds.enterprise.license_file in neo4j.conf).

// 4a) Memory estimate before running on a big graph
CALL gds.louvain.stream.estimate('graph_no_hubs', {})
YIELD nodeCount, relationshipCount, bytesMin, bytesMax, requiredMemory;

// 4b) Weakly connected components: how many islands, how big
CALL gds.wcc.stream('graph_no_hubs', {concurrency: 4})
YIELD nodeId, componentId
RETURN componentId, count(*) AS size ORDER BY size DESC LIMIT 10;

// 4c) Louvain: communities (stream first, write once you like the result)
CALL gds.louvain.stream('graph_no_hubs', {concurrency: 4})
YIELD nodeId, communityId
RETURN communityId, count(*) AS size ORDER BY size DESC LIMIT 10;

CALL gds.louvain.write('graph_no_hubs', {writeProperty: 'community_id', concurrency: 4})
YIELD communityCount, modularity, nodePropertiesWritten;
