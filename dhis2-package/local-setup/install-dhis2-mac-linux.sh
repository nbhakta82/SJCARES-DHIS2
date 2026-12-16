#!/bin/bash
# A private DHIS2 test server on a Mac (or Linux) without Docker and without administrator rights.
#
#     bash install-dhis2-mac-linux.sh                 # installs into ~/dhis2-local
#     bash install-dhis2-mac-linux.sh ~/my-dhis2      # or a folder of your choice
#
# Downloads about 700 MB: micromamba (a small package manager), Java 17, PostgreSQL with PostGIS, Tomcat 11 and
# DHIS2 2.43.3 (checked against its published SHA-256). Everything stays in that one folder; delete the folder to
# remove it all. The server only listens on this computer (127.0.0.1). Do not put real patients in a test server.
# Settings you can change: PG_PORT (default 5433), WEB_PORT (8080), SHUTDOWN_PORT (8005, Tomcat's internal stop port),
# DHIS2_WAR (path to a .war you already have). For a second copy on the same computer, change all three ports.
set -euo pipefail

DIR="${1:-$HOME/dhis2-local}"
PG_PORT="${PG_PORT:-5433}"
WEB_PORT="${WEB_PORT:-8080}"
SHUTDOWN_PORT="${SHUTDOWN_PORT:-8005}"
WAR_URL="https://releases.dhis2.org/43/dhis2-stable-43.3.0.war"
WAR_SHA="45cd009cf29a338bcc7d993c7a33993caaaad0712e1405a3115a946081c6e348"
TOMCAT_VER="11.0.30"
TOMCAT_URL="https://archive.apache.org/dist/tomcat/tomcat-11/v$TOMCAT_VER/bin/apache-tomcat-$TOMCAT_VER.tar.gz"

say() { printf '\n\033[1m%s\033[0m\n' "$*"; }
case "$(uname -s)-$(uname -m)" in
  Darwin-arm64) PLAT=osx-arm64 ;; Darwin-x86_64) PLAT=osx-64 ;;
  Linux-x86_64) PLAT=linux-64 ;; Linux-aarch64) PLAT=linux-aarch64 ;;
  *) echo "Not supported here: $(uname -s) $(uname -m). Use the Docker route instead."; exit 1 ;;
esac
[ -e "$DIR/pgdata" ] && { echo "$DIR already has a DHIS2 install. Use its start-dhis2.sh, or choose another folder."; exit 1; }
in_use() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }
for p in "$PG_PORT" "$WEB_PORT" "$SHUTDOWN_PORT"; do
  in_use "$p" && { echo "Port $p is already in use on this computer (perhaps another DHIS2 or Tomcat is running)."
    echo "Stop that program, or choose other ports, for example:  PG_PORT=5434 WEB_PORT=8081 SHUTDOWN_PORT=8006 bash $0"; exit 1; }
done
mkdir -p "$DIR" && cd "$DIR" && DIR="$(pwd)"

say "1/5  Java 17 and PostgreSQL with PostGIS (micromamba, conda-forge)"
[ -x bin/micromamba ] || curl -fsSL "https://micro.mamba.pm/api/micromamba/$PLAT/latest" | tar -xj bin/micromamba
./bin/micromamba create -y -q -r "$DIR/mamba" -p "$DIR/env" -c conda-forge postgresql postgis openjdk=17
JAVA_HOME="$DIR/env/lib/jvm"; [ -x "$JAVA_HOME/bin/java" ] || JAVA_HOME="$DIR/env"

say "2/5  Database"
PGPASS="$(head -c 600 /dev/urandom | LC_ALL=C tr -dc 'A-Za-z0-9' | cut -c1-24)"
printf '%s' "$PGPASS" > pgpass.txt && chmod 600 pgpass.txt
./env/bin/initdb -D pgdata -U dhis --pwfile=pgpass.txt --auth=scram-sha-256 -E UTF8 >/dev/null
printf "\nport = %s\nlisten_addresses = 'localhost'\n" "$PG_PORT" >> pgdata/postgresql.conf
./env/bin/pg_ctl -D pgdata -l pg.log -w start >/dev/null
PGPASSWORD="$PGPASS" ./env/bin/createdb -h localhost -p "$PG_PORT" -U dhis dhis2
PGPASSWORD="$PGPASS" ./env/bin/psql -q -h localhost -p "$PG_PORT" -U dhis -d dhis2 \
  -c "CREATE EXTENSION IF NOT EXISTS postgis; CREATE EXTENSION IF NOT EXISTS btree_gin; CREATE EXTENSION IF NOT EXISTS pg_trgm;"

say "3/5  Tomcat $TOMCAT_VER"
curl -fsSL "$TOMCAT_URL" | tar -xz && mv "apache-tomcat-$TOMCAT_VER" tomcat
# DHIS2 apps use [ ] { } | in their web addresses; Tomcat must allow them. Only this computer can connect.
sed -i.bak "s#<Connector port=\"8080\"#<Connector address=\"127.0.0.1\" port=\"$WEB_PORT\" relaxedPathChars=\"[]\" relaxedQueryChars=\"[]{}|\"#" tomcat/conf/server.xml
sed -i.bak 's#appBase="webapps"#appBase="apps"#' tomcat/conf/server.xml
sed -i.bak "s#<Server port=\"8005\"#<Server port=\"$SHUTDOWN_PORT\"#" tomcat/conf/server.xml
grep -q "<Server port=\"$SHUTDOWN_PORT\"" tomcat/conf/server.xml || { echo "Could not set Tomcat's shutdown port"; exit 1; }
grep -q "relaxedQueryChars" tomcat/conf/server.xml || { echo "Could not configure Tomcat (server.xml changed?)"; exit 1; }
mkdir -p tomcat/apps home
cat > tomcat/bin/setenv.sh <<EOF
export JAVA_HOME="$JAVA_HOME"
export DHIS2_HOME="$DIR/home"
export CATALINA_OPTS="-Xms1500m -Xmx4000m -Djava.awt.headless=true"
export CATALINA_PID="$DIR/tomcat/tomcat.pid"
EOF

say "4/5  DHIS2 2.43.3"
if [ -n "${DHIS2_WAR:-}" ]; then cp "$DHIS2_WAR" tomcat/apps/ROOT.war; else curl -fL --progress-bar -o tomcat/apps/ROOT.war "$WAR_URL"; fi
HAVE="$( (shasum -a 256 tomcat/apps/ROOT.war 2>/dev/null || sha256sum tomcat/apps/ROOT.war) | cut -d' ' -f1)"
[ "$HAVE" = "$WAR_SHA" ] || { echo "The DHIS2 file does not match its published checksum; download it again."; rm -f tomcat/apps/ROOT.war; exit 1; }
cat > home/dhis.conf <<EOF
connection.dialect = org.hibernate.dialect.PostgreSQLDialect
connection.driver_class = org.postgresql.Driver
connection.url = jdbc:postgresql://localhost:$PG_PORT/dhis2
connection.username = dhis
connection.password = $PGPASS
EOF
chmod 600 home/dhis.conf

say "5/5  Start and stop scripts"
cat > start-dhis2.sh <<'EOF'
#!/bin/bash
# Starts the database and DHIS2. Open the address below after 1 to 3 minutes (first start: up to 5).
cd "$(dirname "$0")"
./env/bin/pg_ctl -D pgdata status >/dev/null 2>&1 || ./env/bin/pg_ctl -D pgdata -l pg.log -w start
./tomcat/bin/startup.sh >/dev/null
EOF
echo "echo \"DHIS2 is starting: http://localhost:$WEB_PORT  (user admin, password district; change it after logging in)\"" >> start-dhis2.sh
cat > stop-dhis2.sh <<'EOF'
#!/bin/bash
# Stops DHIS2 and the database.
cd "$(dirname "$0")"
# Ask DHIS2 to stop, wait up to 60 seconds, then force it; only then stop the database.
./tomcat/bin/shutdown.sh 60 -force >/dev/null 2>&1
./env/bin/pg_ctl -D pgdata -m fast stop
EOF
chmod +x start-dhis2.sh stop-dhis2.sh
./env/bin/pg_ctl -D pgdata -m fast stop >/dev/null

say "Installed in $DIR"
echo "Start:  $DIR/start-dhis2.sh      Stop:  $DIR/stop-dhis2.sh"
echo "Then load the registry:  python3 load_sjcares.py --server http://localhost:$WEB_PORT --demo-hospital --analytics"
