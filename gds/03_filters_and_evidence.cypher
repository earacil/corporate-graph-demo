// Step 3: filtered projections (source / role / date) and evidence recovery.
// Prerequisite: gds/01_project.cypher already ran ('graph_penalised' is in the catalog).
// Dates are epoch days: 2015-01-01 = 16436, 2020-01-01 = 18262.
:param source_id => 'E000000365'
:param target_id => 'E000000416'
:param since_epoch_day => 16436

// 3a) Derive a sub-graph from the in-memory one (no re-read from disk).
//     source_code: 1 = BORME, 2 = INTERNAL_REGISTRY          active: 1 = in force, 0 = terminated
//     role_code:   1 ADMINISTRADOR_UNICO, 2 ADMINISTRADOR_SOLIDARIO, 3 ADMINISTRADOR_MANCOMUNADO, 4 CONSEJERO,
//                  5 PRESIDENTE, 6 SECRETARIO, 7 APODERADO, 8 LIQUIDADOR, 9 SOCIO_UNICO
CALL gds.graph.filter(
  'graph_borme_active', 'graph_penalised', '*',
  'r.source_code = 1 AND r.active = 1 AND r.start_epoch_day >= $since',
  {parameters: {since: $since_epoch_day}}
) YIELD graphName, nodeCount, relationshipCount;

// 3a-bis) Only administrator-type links (role_code 1-3), any source, any date, in force or not.
CALL gds.graph.filter('graph_admins', 'graph_penalised', '*', 'r.role_code <= 3')
YIELD graphName, nodeCount, relationshipCount;

// 3b) Hubs out: drop nodes with degree above a threshold (alternative to the penalty, or on top of it).
CALL gds.graph.filter('graph_no_hubs', 'graph_penalised', 'n.degree <= 1000', '*')
YIELD graphName, nodeCount, relationshipCount;

// 3c) Path on the filtered graph + EVIDENCE.
//     GDS returns node ids only (no relationship ids, no text properties), so for every hop we go back to the
//     stored graph, apply THE SAME filter, and take the cheapest relationship between the two nodes
//     (parallel relationships are possible). `alternatives` counts the other relationships between that pair.
//     If the pair is not connected in the filtered graph, the query returns no rows: try another pair or loosen the filter.
MATCH (s:Entity {entity_id: $source_id}), (t:Entity {entity_id: $target_id})
CALL gds.shortestPath.dijkstra.stream('graph_borme_active', {
  sourceNode: s, targetNodes: t, relationshipWeightProperty: 'cost'
})
YIELD index, totalCost, nodeIds
WITH index, totalCost, [id IN nodeIds | gds.util.asNode(id)] AS nodes
UNWIND range(0, size(nodes) - 2) AS i
WITH index, totalCost, i, nodes[i] AS a, nodes[i + 1] AS b
CALL (a, b) {
  MATCH (a)-[r:RELATED_TO]-(b)
  WHERE r.source_code = 1 AND r.active = 1 AND r.start_epoch_day >= $since_epoch_day
  WITH r ORDER BY r.base_cost ASC
  WITH collect(r) AS rels
  RETURN rels[0] AS best, size(rels) - 1 AS alternatives
}
RETURN index, totalCost, i + 1 AS hop,
       a.name AS from_entity, b.name AS to_entity,
       best.role AS role, best.source AS source, best.start_date AS start_date, best.end_date AS end_date,
       best.evidence_ref AS evidence, alternatives
ORDER BY index, hop;

// 3d) Evidence for ONE node, all its relationships (what an analyst opens to justify an edge).
MATCH (a:Entity {entity_id: $source_id})-[r:RELATED_TO]-(b:Entity)
RETURN b.entity_id, b.name, r.role, r.source, r.start_date, r.end_date, r.evidence_ref, r.termination_evidence
ORDER BY r.start_date DESC LIMIT 20;
