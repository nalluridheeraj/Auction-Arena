# AWS guest preview

The owner selected an AWS Free-plan preview. Verify eligibility and remaining
credits privately before launching. Do not upgrade the account. Free-plan
access ends when the plan or credits expire. Keep Render available as the
existing permanent-free fallback. Account balances, expiry dates and
verification status must not be recorded in this public repository.

Launch one Amazon Linux 2023 x86 EC2 instance in us-east-1, t3.micro with Standard
CPU credits, 16 GiB encrypted gp3 storage, IMDSv2 required, and one public IPv4.
Open only TCP 80 and 443. Disable inbound SSH. No instance IAM role, load
balancer, NAT gateway, RDS, ECR, paid DNS, or additional instance is needed.
The observed compute rate is $0.0104/hour before credits. Disk, public IPv4 and
any excess data transfer also consume credits. The Free account plan is the
no-charge boundary, not a budget notification.

Pass a reviewed 40-character commit SHA to `bootstrap.sh` from instance user
data. The bootstrap downloads that immutable repository revision, builds the
image, generates an isolated database credential on the server, and runs a
single auction process. It does not contain any existing credentials.

PostgreSQL is private on the Docker network with verified TLS, stored on the
encrypted root volume. No Render/Neon accounts, sessions, rooms or credentials
are copied. Caddy serves HTTPS and WebSockets through a free `sslip.io` hostname
derived from the assigned IP. Port 80 provides certificate challenges and HTTPS
redirects. This hostname depends on third-party DNS and changes if AWS changes
the IP after a stop/start. A restart policy restarts containers after reboot.
If the IP changes, update `ARENA_ORIGIN` and the Caddyfile before reopening.

The bootstrap emits `AUCTIONARENA_DEPLOYED=https://...` in the EC2 system log
after app readiness. Verify public HTTPS readiness separately, then guest entry,
both edition catalogs, and two independent guest sessions joining the same
private room. Do not report success based solely on the bootstrap log.

This is a single-host preview. The root volume is the database failure domain.
Keep the current admission limits (three active rooms, 20 WebSockets). Back up
before any replacement, deletion, or migration. No physical multi-device or
production-scale claim is implied by two-session smoke checks.

