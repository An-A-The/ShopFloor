#!/bin/bash
# PostgreSQL initialisation script.
# Runs once when the postgres container is first started (empty volume).
# Creates four logical databases, one dedicated role per service.
# Passwords are read from environment variables passed to the postgres container.
set -e

PROD_PASS="${PRODUCTION_DB_PASSWORD:-prod_pass}"
QUALITY_PASS="${QUALITY_DB_PASSWORD:-quality_pass}"
INTEL_PASS="${INTELLIGENCE_DB_PASSWORD:-intel_pass}"
INCIDENT_PASS="${INCIDENT_DB_PASSWORD:-incident_pass}"

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-EOSQL
    -- Databases
    CREATE DATABASE production_db;
    CREATE DATABASE quality_db;
    CREATE DATABASE intelligence_db;
    CREATE DATABASE incident_db;

    -- Dedicated roles, one per service
    CREATE ROLE production_user WITH LOGIN PASSWORD '${PROD_PASS}';
    CREATE ROLE quality_user    WITH LOGIN PASSWORD '${QUALITY_PASS}';
    CREATE ROLE intelligence_user WITH LOGIN PASSWORD '${INTEL_PASS}';
    CREATE ROLE incident_user   WITH LOGIN PASSWORD '${INCIDENT_PASS}';

    -- Database ownership
    GRANT ALL PRIVILEGES ON DATABASE production_db   TO production_user;
    GRANT ALL PRIVILEGES ON DATABASE quality_db      TO quality_user;
    GRANT ALL PRIVILEGES ON DATABASE intelligence_db TO intelligence_user;
    GRANT ALL PRIVILEGES ON DATABASE incident_db     TO incident_user;

    -- Revoke default PUBLIC connect so roles can only reach their own database.
    -- PostgreSQL grants CONNECT to PUBLIC on every database by default.
    REVOKE CONNECT ON DATABASE production_db   FROM PUBLIC;
    REVOKE CONNECT ON DATABASE quality_db      FROM PUBLIC;
    REVOKE CONNECT ON DATABASE intelligence_db FROM PUBLIC;
    REVOKE CONNECT ON DATABASE incident_db     FROM PUBLIC;
EOSQL

# Grant public schema privileges inside each database.
# Must connect to each database individually.
for entry in "production_db:production_user" "quality_db:quality_user" "intelligence_db:intelligence_user" "incident_db:incident_user"; do
    db="${entry%%:*}"
    role="${entry##*:}"
    psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$db" <<-EOSQL
        GRANT ALL ON SCHEMA public TO ${role};
        ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES    TO ${role};
        ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON SEQUENCES TO ${role};
EOSQL
    echo "Configured schema privileges for ${role} on ${db}"
done

echo "Database initialisation complete."
