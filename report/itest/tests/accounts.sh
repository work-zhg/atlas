#!/bin/sh
set -eu
for name in reader writer; do
  psql -v ON_ERROR_STOP=1 -U postgres -d "$POSTGRES_DB" -v password="$(cat "/secret/$name")" <<SQL
CREATE ROLE $name LOGIN PASSWORD :'password';
SQL
done
