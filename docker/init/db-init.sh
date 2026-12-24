#!/bin/sh
# Creates the application's and Keycloak's own database and role, neither of
# them a superuser. Safe to run on every start; also applies a changed password.
set -eu
psql -v ON_ERROR_STOP=1 -d postgres <<'SQL'
\set QUIET on
\getenv app_user ZIONHQ_DB_USER
\getenv app_password ZIONHQ_DB_PASSWORD
\getenv app_db ZIONHQ_DB_NAME
\getenv kc_password ZIONHQ_KEYCLOAK_DB_PASSWORD
SET log_statement = 'none';
SET password_encryption = 'scram-sha-256';

SELECT format('CREATE ROLE %I', :'app_user')
 WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = :'app_user') \gexec
ALTER ROLE :"app_user" LOGIN NOSUPERUSER PASSWORD :'app_password';
SELECT format('CREATE DATABASE %I OWNER %I', :'app_db', :'app_user')
 WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = :'app_db') \gexec
REVOKE ALL ON DATABASE :"app_db" FROM PUBLIC;

SELECT 'CREATE ROLE keycloak'
 WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'keycloak') \gexec
ALTER ROLE keycloak LOGIN NOSUPERUSER PASSWORD :'kc_password';
SELECT 'CREATE DATABASE keycloak OWNER keycloak'
 WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'keycloak') \gexec
REVOKE ALL ON DATABASE keycloak FROM PUBLIC;
SQL
echo "databases ready"
