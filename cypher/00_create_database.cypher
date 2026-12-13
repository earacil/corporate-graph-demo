// Create the demo database. Run it against the SYSTEM database (cypher-shell -d system, or pick "system" in the Query tool).
// WAIT makes the statement return only when the database is online.
// Requires Enterprise Edition (Neo4j Desktop includes a Developer licence); Community Edition has a single user database.
CREATE DATABASE corpgraph IF NOT EXISTS WAIT;
