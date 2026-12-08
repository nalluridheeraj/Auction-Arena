#!/bin/bash
# Amazon Linux 2023, one EC2 host, no IAM role or external secrets required.
# Invoke with one immutable, reviewed Git commit SHA.
set -euo pipefail
umask 077
ARENA_COMMIT="${1:?Pass an immutable Git commit SHA}"
[[ "$ARENA_COMMIT" =~ ^[0-9a-f]{40}$ ]]
dnf install -y docker git openssl
systemctl enable --now docker
install -d -m 700 /opt/auctionarena
cd /opt/auctionarena
if [ ! -f /swapfile ]; then
  fallocate -l 2G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile
  swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi
git clone https://github.com/nalluridheeraj/Auction-Arena.git app
git -C app checkout --detach "$ARENA_COMMIT"
docker build -t auctionarena:"$ARENA_COMMIT" app
TOKEN=$(curl -fsS -X PUT -H 'X-aws-ec2-metadata-token-ttl-seconds: 60' http://169.254.169.254/latest/api/token)
PUBLIC_IP=$(curl -fsS -H "X-aws-ec2-metadata-token: $TOKEN" http://169.254.169.254/latest/meta-data/public-ipv4)
unset TOKEN
ARENA_HOST="auctionarena.${PUBLIC_IP}.sslip.io"
docker network create arena
docker volume create arena-pg
docker volume create arena-caddy
docker volume create arena-caddy-config
install -d -m 755 tls
openssl req -x509 -newkey rsa:2048 -nodes -days 365 -subj '/CN=postgres' \
  -addext 'subjectAltName=DNS:postgres' -keyout tls/server.key -out tls/server.crt
chmod 644 tls/server.crt
chown 999:999 tls/server.key
cat > tls/pg_hba.conf <<'HBA'
local all all trust
hostssl all all 0.0.0.0/0 scram-sha-256
host all all 0.0.0.0/0 reject
HBA
chmod 644 tls/pg_hba.conf
DB_PASSWORD=$(openssl rand -hex 32)
cat > postgres.env <<EOF
POSTGRES_USER=arena
POSTGRES_PASSWORD=$DB_PASSWORD
POSTGRES_DB=arena
EOF
cat > app.env <<EOF
ARENA_DATABASE_URL=postgresql+psycopg://arena:$DB_PASSWORD@postgres:5432/arena?sslmode=verify-full&sslrootcert=/tls/server.crt
ARENA_ORIGIN=https://$ARENA_HOST
ARENA_GUEST_ACCESS=1
ARENA_LOCAL_LOGIN=0
PORT=10000
EOF
unset DB_PASSWORD
docker run -d --name postgres --network arena --restart unless-stopped \
  --memory 256m --log-opt max-size=5m --log-opt max-file=2 \
  --env-file postgres.env -v arena-pg:/var/lib/postgresql \
  -v /opt/auctionarena/tls:/tls:ro postgres:18-bookworm \
  -c ssl=on -c ssl_cert_file=/tls/server.crt -c ssl_key_file=/tls/server.key \
  -c hba_file=/tls/pg_hba.conf -c shared_buffers=32MB -c max_connections=30
# The image's temporary initializer listens only on a Unix socket. Wait for
# the final server to authenticate the same TLS connection the app will use.
database_ready() {
  docker exec postgres sh -ec 'PGPASSWORD="$POSTGRES_PASSWORD" PGCONNECT_TIMEOUT=3 PGSSLMODE=verify-full PGSSLROOTCERT=/tls/server.crt psql -wqAt -h postgres -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT 1"' >/dev/null
}
for attempt in $(seq 1 60); do
  if database_ready; then break; fi
  sleep 2
done
database_ready
docker run -d --name arena-app --network arena --restart unless-stopped \
  --memory 384m --log-opt max-size=5m --log-opt max-file=2 \
  --env-file app.env -p 127.0.0.1:10000:10000 \
  -v /opt/auctionarena/tls/server.crt:/tls/server.crt:ro \
  auctionarena:"$ARENA_COMMIT" python -m arena.hosted
for attempt in $(seq 1 90); do
  if curl -fsS http://127.0.0.1:10000/ready -H "Host: $ARENA_HOST"; then break; fi
  sleep 2
done
curl -fsS http://127.0.0.1:10000/ready -H "Host: $ARENA_HOST"
cat > Caddyfile <<EOF
$ARENA_HOST {
    encode zstd gzip
    reverse_proxy arena-app:10000
}
EOF
chmod 644 Caddyfile
docker run -d --name arena-proxy --network arena --restart unless-stopped \
  --memory 128m --log-opt max-size=5m --log-opt max-file=2 \
  -p 80:80 -p 443:443 \
  -v /opt/auctionarena/Caddyfile:/etc/caddy/Caddyfile:ro \
  -v arena-caddy:/data -v arena-caddy-config:/config caddy:2-alpine
echo "AUCTIONARENA_DEPLOYED=https://$ARENA_HOST"

