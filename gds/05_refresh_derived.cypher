// After an incremental load, derived values are stale: new relationships change the degree of existing nodes.
//
//  1. Degree: cypher/20_load_incremental_online.cypher (step 4) and python/loader_core.py refresh it only for the
//     touched nodes. After a neo4j-admin incremental import nothing refreshes it: run gds/00_degree.cypher (exact, whole graph).
//  2. Rebuild the projections: gds/01_project.cypher. Projections live in memory and are not updated by writes.
//
// There is no stored penalised weight to rewrite: 01_project.cypher computes cost from the degrees at projection time,
// so alpha can change per run and an incremental load never forces a rewrite of the relationships.
// Check for stale projections:  CALL gds.graph.list() YIELD graphName, creationTime;  CALL gds.graph.drop('graph_penalised');
