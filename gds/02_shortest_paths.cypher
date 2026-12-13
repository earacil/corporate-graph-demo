// Step 2: weighted shortest paths (Dijkstra) and k alternatives (Yen's), with and without the degree penalty.
// Pick two real ids first, e.g.  MATCH (n:Entity) RETURN n.entity_id, n.name ORDER BY n.degree LIMIT 5;
:param source_id => 'E000000365'
:param target_id => 'E000000416'
:param k => 5
:param max_hops => 6

// Expected on the default synthetic dataset (10,000 nodes, seed 42, alpha 0.5), computed offline with networkx
// (the same formula as the projection), not with Neo4j:
//   plain cost       Sergio Rubio Ramos -> Servicios Aurora S.L. (degree 5,344) -> Capital Levante S.L.        2 hops
//   penalised cost   Sergio Rubio Ramos -> Promociones Iberia S.L. (degree 50)  -> Capital Levante S.L.        2 hops
// Over 400 random pairs the average degree of the intermediate nodes drops from about 1,870 to about 520,
// with almost the same number of hops (2.8). Run this file after the delta load and numbers will differ slightly.

// 2a) Dijkstra, penalised: best single path
MATCH (s:Entity {entity_id: $source_id}), (t:Entity {entity_id: $target_id})
CALL gds.shortestPath.dijkstra.stream('graph_penalised', {
  sourceNode: s, targetNodes: t, relationshipWeightProperty: 'cost'
})
YIELD index, totalCost, nodeIds, costs
RETURN index, totalCost, size(nodeIds) - 1 AS hops,
       [id IN nodeIds | gds.util.asNode(id).name] AS path,
       [id IN nodeIds | gds.util.asNode(id).degree] AS degrees;

// 2b) Same query on the plain graph: compare the paths and the degrees of the intermediate nodes.
MATCH (s:Entity {entity_id: $source_id}), (t:Entity {entity_id: $target_id})
CALL gds.shortestPath.dijkstra.stream('graph_plain', {
  sourceNode: s, targetNodes: t, relationshipWeightProperty: 'cost'
})
YIELD index, totalCost, nodeIds
RETURN index, totalCost, size(nodeIds) - 1 AS hops,
       [id IN nodeIds | gds.util.asNode(id).name] AS path,
       [id IN nodeIds | gds.util.asNode(id).degree] AS degrees;

// 2c) Yen's: the k best paths between the same pair (alternative explanations for an investigator).
//     Yen's finds the k cheapest paths of ANY length; the hop limit is applied afterwards,
//     so ask for a few more paths than you need.
MATCH (s:Entity {entity_id: $source_id}), (t:Entity {entity_id: $target_id})
CALL gds.shortestPath.yens.stream('graph_penalised', {
  sourceNode: s, targetNode: t, k: $k, relationshipWeightProperty: 'cost'
})
YIELD index, totalCost, nodeIds
WITH index, totalCost, nodeIds WHERE size(nodeIds) - 1 <= $max_hops
RETURN index, totalCost, size(nodeIds) - 1 AS hops,
       [id IN nodeIds | gds.util.asNode(id).name] AS path;

// 2d) One source, several targets in one call (fan-out from a person of interest).
MATCH (s:Entity {entity_id: $source_id})
MATCH (t:Entity) WHERE t.entity_id IN ['E000000416', 'E000000007', 'E000000011']
WITH s, collect(t) AS targets
CALL gds.shortestPath.dijkstra.stream('graph_penalised', {
  sourceNode: s, targetNodes: targets, relationshipWeightProperty: 'cost'
})
YIELD index, targetNode, totalCost, nodeIds
RETURN gds.util.asNode(targetNode).entity_id AS target, totalCost, size(nodeIds) - 1 AS hops
ORDER BY totalCost;

// 2e) Unweighted comparison with native Cypher (no GDS): fewest hops, ignoring weights.
//     Hop-bounded and unweighted. Use it on small samples only: on hubs the search space explodes.
MATCH (a:Entity {entity_id: $source_id}), (b:Entity {entity_id: $target_id})
MATCH p = SHORTEST 3 (a)-[:RELATED_TO]-{1,6}(b)
RETURN [n IN nodes(p) | n.name] AS path, length(p) AS hops;
