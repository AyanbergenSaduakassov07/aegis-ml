#!/usr/bin/env bash
# Offline validation for every Terraform root under infra/terraform (no Azure credentials,
# no backend, nothing billable). CI-ready: exits non-zero on the first failure.
set -euo pipefail

cd "$(dirname "$0")"

terraform fmt -check -recursive -diff

for dir in modules/*/ envs/*/; do
  echo "==> ${dir}"
  terraform -chdir="${dir}" init -backend=false -input=false -no-color >/dev/null
  terraform -chdir="${dir}" validate -no-color
  # Offline plans against mocked providers (no credentials needed).
  if [ -d "${dir}tests" ]; then
    var_file=()
    [ -f "${dir}terraform.tfvars.example" ] && var_file=(-var-file=terraform.tfvars.example)
    terraform -chdir="${dir}" test -no-color "${var_file[@]+"${var_file[@]}"}"
  fi
  if command -v tflint >/dev/null 2>&1; then
    tflint --chdir="${dir}" --no-color
  fi
done

echo "All Terraform roots validated."
