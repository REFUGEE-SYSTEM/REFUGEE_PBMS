# Fresh Machine Setup Guide

This guide sets up all six Refugee-Project repositories (`Refugee-Registry`, `Refugee-SPAR`, `Refugee-G2P-Bridge`, `Refugee-PBMS`, `Refugee-Dashboard`, `Staff-Portal-Hub`) on a fresh machine.

> **Important:** Always invoke scripts with `bash scripts/...` so file-mode differences never block setup. Never commit or print `.env` values.

## 1. One-Command Bootstrap

From `Refugee-PBMS/`:

```bash
bash scripts/bootstrap.sh
```

`bootstrap.sh` is idempotent (safe to run twice) and runs in order:
1. `bash scripts/init-env.sh` in each repo (including generating `BRIDGE_AGENCY_DEMO_TOKEN` in `Refugee-G2P-Bridge/.env` without printing it).
2. `bash scripts/up.sh` for Registry, SPAR, Bridge, PBMS, and Dashboard.
3. `bash scripts/seed-demo.sh` in Bridge (treasury account `1000000001` in UGX) and `bash scripts/seed-demo.sh` in SPAR (demo bank accounts).
4. `bash scripts/seed-programs.sh` in PBMS (creates programmes, Uganda master data, and cash sponsor bank `additional_info` links).
5. Dashboard read-only grant scripts in `Refugee-Dashboard`.
6. Final `bash scripts/diagnose-environment.sh` check.

## 2. Updating an Existing Machine

From `Refugee-PBMS/`:

```bash
bash scripts/update-all.sh
```

`update-all.sh` pulls `Refugee-G2P-Bridge` first, then `Refugee-PBMS`, then the remaining repos, rebuilds only what changed, applies missing setup, and runs `diagnose-environment.sh`. It refuses to run if any repo has uncommitted changes or is on a feature branch.

## 3. Checking Environment Health

Run at any time (read-only, prints no secrets):

```bash
bash scripts/diagnose-environment.sh
```

## 4. Remote Access to Dashboards

Dashboard ports (`8480`–`8483`) are bound to `127.0.0.1` by design. To view them from another machine, use an SSH tunnel:

```bash
ssh -L 8480:127.0.0.1:8480 -L 8481:127.0.0.1:8481 -L 8482:127.0.0.1:8482 -L 8483:127.0.0.1:8483 <user>@<host>
```
