#!/usr/bin/env bash
# neo4j-admin database import incremental from CSV: adds NEW nodes and relationships to an existing database.
# (Updates such as the terminations are not done here: use cypher/20_load_incremental_online.cypher, step 3.)
#
#   NEO4J_HOME="/path/to/dbms-xxxx" ./admin/import_incremental.sh dry-run   # validate the files first
#   NEO4J_HOME=... ./admin/import_incremental.sh all                         # database stopped for the whole run
#   NEO4J_HOME=... ./admin/import_incremental.sh prepare | build | merge     # staged: shorter downtime
#
# Stages and database state:  prepare [stopped] -> build [online, read-only] -> merge [stopped]
# `all` does the three in one command and needs the database stopped.
#   Stop / start a database (system database):  STOP DATABASE corpgraph WAIT;   START DATABASE corpgraph WAIT;
#   Read-only for build:                         ALTER DATABASE corpgraph SET ACCESS READ ONLY;  (back: READ WRITE)
#
# Requirements: the uniqueness constraint on Entity.entity_id (cypher/01_schema.cypher; the import in this repo creates it)
# and a BACKUP first: a failed or aborted merge stage "may corrupt the database".
# Open question to confirm: Parquet input for incremental (the manual documents CSV).
set -euo pipefail
: "${NEO4J_HOME:?set NEO4J_HOME to the DBMS folder (contains bin/neo4j-admin)}"
HERE="$(cd "$(dirname "$0")/.." && pwd)"
DB="${DB:-corpgraph}"
D="${DELTA:-$HERE/data/admin/delta}"
STAGE="${1:-dry-run}"

ADMIN="$NEO4J_HOME/bin/neo4j-admin database import incremental"
SRC=(--nodes="$D/entities-header.csv,$D/entities_delta.csv"
     --relationships=RELATED_TO="$D/relationships-header.csv,$D/relationships_delta.csv")

case "$STAGE" in
  dry-run)  $ADMIN --dry-run=true "${SRC[@]}" "$DB" ;;
  all)      echo "STOP DATABASE $DB WAIT;  must have been run"; $ADMIN --stage=all --force "${SRC[@]}" "$DB" ;;
  prepare)  echo "database must be stopped"; $ADMIN --stage=prepare --force "${SRC[@]}" "$DB" ;;
  build)    echo "database online and READ ONLY"; $ADMIN --stage=build --force "${SRC[@]}" "$DB" ;;
  merge)    echo "database must be stopped"; $ADMIN --stage=merge --force "$DB" ;;   # no --nodes / --relationships
  *) echo "usage: $0 [dry-run|all|prepare|build|merge]"; exit 2 ;;
esac

echo
echo "Afterwards: START DATABASE $DB WAIT; apply the terminations (cypher/20, step 3), refresh degrees (gds/00_degree.cypher)."
