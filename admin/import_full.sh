#!/usr/bin/env bash
# neo4j-admin database import full from CSV. Offline, creates a NEW database. Fastest way to load the first time.
#
# Neo4j Desktop v2 (macOS):
#   1. Instance card > Open folder > DBMS : that folder is NEO4J_HOME. neo4j-admin lives in NEO4J_HOME/bin.
#   2. STOP the DBMS in Desktop before running this script.
#   3. Needs a JDK of the version the DBMS requires (Neo4j 2026.x: Java 21). If `java -version` is not suitable, set JAVA_HOME.
#   4. After it ends: START the DBMS and, in the system database:  CREATE DATABASE corpgraph IF NOT EXISTS WAIT;
#
#   NEO4J_HOME="/path/to/dbms-xxxx" ./admin/import_full.sh
#
set -euo pipefail
: "${NEO4J_HOME:?set NEO4J_HOME to the DBMS folder (contains bin/neo4j-admin)}"
HERE="$(cd "$(dirname "$0")/.." && pwd)"
DB="${DB:-corpgraph}"
DATA="${DATA:-$HERE/data/admin}"

# --nodes=<header>,<data>      header file first. The header defines :ID(Ent), :LABEL and types (incorporation_date:date, rel_id:long...)
# --relationships=RELATED_TO=... relationship type given here, so the data file needs no :TYPE column
# --format=block + --schema     create constraints/indexes during the import (Enterprise, block format)
# --overwrite-destination       replaces the database if it already exists: remove it for a first, safe run
# --report-file                 bad rows (duplicates, missing endpoints) are listed here
# Add --skip-duplicate-nodes=true --skip-bad-relationships=true if the real data is not clean (slower).
"$NEO4J_HOME/bin/neo4j-admin" database import full "$DB" \
  --format=block \
  --schema="$HERE/cypher/01_schema.cypher" \
  --overwrite-destination=true \
  --report-file="$DATA/import.report" \
  --nodes="$DATA/entities-header.csv,$DATA/entities.csv" \
  --relationships=RELATED_TO="$DATA/relationships-header.csv,$DATA/relationships.csv"

echo
echo "Done. Start the DBMS, then in the system database:  CREATE DATABASE $DB IF NOT EXISTS WAIT;"
echo "Check with cypher/30_checks.cypher (expected: 10,000 nodes, 180,000 relationships)."
