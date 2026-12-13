// Constraints and indexes for the corporate graph. Everything is IF NOT EXISTS, so it is safe to run again.
// Used three ways:
//   1) neo4j-admin database import full ... --schema=cypher/01_schema.cypher   (block format, Enterprise)
//   2) by the loaders (the full load creates them at the right moment, see cypher/10_load_full_online.cypher)
//   3) by hand:  cypher-shell -d corpgraph -f cypher/01_schema.cypher

// Node identity. Needed by MERGE, by neo4j-admin incremental import, and by every lookup on entity_id.
CREATE CONSTRAINT entity_id_unique IF NOT EXISTS
FOR (n:Entity) REQUIRE n.entity_id IS UNIQUE;

// Stable key of each relationship (assigned upstream): idempotent loads and a clean evidence trail.
CREATE CONSTRAINT related_to_rel_id_unique IF NOT EXISTS
FOR ()-[r:RELATED_TO]-() REQUIRE r.rel_id IS UNIQUE;

// Used when building GDS projections (filters by date and source) and for hub filters.
CREATE INDEX related_to_start_date IF NOT EXISTS FOR ()-[r:RELATED_TO]-() ON (r.start_date);
CREATE INDEX related_to_source IF NOT EXISTS FOR ()-[r:RELATED_TO]-() ON (r.source);
CREATE INDEX entity_degree IF NOT EXISTS FOR (n:Entity) ON (n.degree);
