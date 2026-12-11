#!/usr/bin/env bash
set -euo pipefail

# Safely update all Refugee-Project repos in order (Bridge, PBMS, then others),
# rebuild only repos whose HEAD changed, re-run missing setup, and run diagnose.
# Never discards local changes: stops if any repo has local edits or is on a feature branch.
# Usage: bash scripts/update-all.sh [--root <project-parent-dir>] [--branch <default-branch>]

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PBMS_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
ROOT_DIR="$(cd "$PBMS_DIR/.." && pwd)"
TARGET_BRANCH="develop"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --root) ROOT_DIR="$2"; shift 2 ;;
    --branch) TARGET_BRANCH="$2"; shift 2 ;;
    -h|--help)
      echo "Usage: bash scripts/update-all.sh [--root <project-parent-dir>] [--branch develop]"
      exit 0
      ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
done

REPOS=(Refugee-G2P-Bridge Refugee-PBMS Refugee-Registry Refugee-SPAR Refugee-Dashboard Staff-Portal-Hub)

# Pre-flight safety check: refuse if any repo has tracked local changes or is on a feature branch
for r in "${REPOS[@]}"; do
  repo_path="$ROOT_DIR/$r"
  if [[ ! -d "$repo_path/.git" ]]; then
    echo "FAIL | $r not found at $repo_path" >&2
    exit 1
  fi
  cur_branch="$(git -C "$repo_path" branch --show-current || true)"
  if [[ "$cur_branch" != "$TARGET_BRANCH" && "$cur_branch" != "main" ]]; then
    echo "FAIL | $r is on branch '$cur_branch' (expected '$TARGET_BRANCH' or 'main'). Stopping without modifying anything." >&2
    exit 1
  fi
  dirty="$(git -C "$repo_path" status --porcelain --untracked-files=no)"
  if [[ -n "$dirty" ]]; then
    echo "FAIL | $r has uncommitted local changes. Commit or stash them before running update-all.sh." >&2
    exit 1
  fi
done

CHANGED_REPOS=()
for r in "${REPOS[@]}"; do
  repo_path="$ROOT_DIR/$r"
  before="$(git -C "$repo_path" rev-parse HEAD)"
  echo "[update-all] Pulling $r..."
  git -C "$repo_path" pull --ff-only
  after="$(git -C "$repo_path" rev-parse HEAD)"
  if [[ "$before" != "$after" ]]; then
    echo "[update-all] $r updated: ${before:0:7} -> ${after:0:7}"
    CHANGED_REPOS+=("$r")
  else
    echo "[update-all] $r already up to date (${after:0:7})"
  fi
done

# Ensure env vars (such as BRIDGE_AGENCY_DEMO_TOKEN) are populated if newly added
if [[ -f "$ROOT_DIR/Refugee-G2P-Bridge/scripts/init-env.sh" ]]; then
  (cd "$ROOT_DIR/Refugee-G2P-Bridge" && bash scripts/init-env.sh)
fi

# Rebuild/restart only repos that changed
for r in "${CHANGED_REPOS[@]}"; do
  if [[ -f "$ROOT_DIR/$r/scripts/up.sh" ]]; then
    echo "[update-all] Rebuilding/starting $r..."
    (cd "$ROOT_DIR/$r" && bash scripts/up.sh)
  fi
done

# Re-run missing setup idempotently if Bridge or PBMS changed
if [[ -f "$ROOT_DIR/Refugee-G2P-Bridge/scripts/create-delivery-confirmations-summary-view.sh" ]]; then
  (cd "$ROOT_DIR/Refugee-G2P-Bridge" && bash scripts/create-delivery-confirmations-summary-view.sh)
fi

if [[ -f "$ROOT_DIR/Refugee-PBMS/scripts/seed-programs.sh" ]]; then
  (cd "$ROOT_DIR/Refugee-PBMS" && bash scripts/seed-programs.sh)
fi

bash "$PBMS_DIR/scripts/diagnose-environment.sh" --root "$ROOT_DIR"
