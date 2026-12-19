#!/bin/bash
# Creates one database and one login per service.
# PostgreSQL runs this once, the first time it starts with an empty volume.
set -euo pipefail

create_service_database() {
  local service="$1"
  local password="$2"

  # :"name" and :'name' let psql quote the values safely.
  psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
    -v db="${service}_db" -v owner="${service}_user" -v password="$password" <<-'EOSQL'
		CREATE ROLE :"owner" LOGIN PASSWORD :'password';
		CREATE DATABASE :"db" OWNER :"owner";
		-- Other services' logins must not be able to connect here.
		REVOKE ALL ON DATABASE :"db" FROM PUBLIC;
	EOSQL
  echo "Created ${service}_db for ${service}_user"
}

create_service_database auth "$AUTH_DB_PASSWORD"
create_service_database booking "$BOOKING_DB_PASSWORD"
create_service_database event "$EVENT_DB_PASSWORD"
create_service_database equipment "$EQUIPMENT_DB_PASSWORD"
create_service_database notification "$NOTIFICATION_DB_PASSWORD"
create_service_database analytics "$ANALYTICS_DB_PASSWORD"
create_service_database audit "$AUDIT_DB_PASSWORD"
