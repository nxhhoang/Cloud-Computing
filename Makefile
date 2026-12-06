.PHONY: env package infra destroy train upload-model deploy simulate logs test verify-throughput clean

env:
	@test -f .env || cp .env.example .env

# Package the 3 Lambda functions into .build (Terraform zips from these directories)
package:
	./scripts/package_lambdas.sh

# Create the whole infrastructure on AWS; Lambda packaging runs first
# .env is sourced and exported to Terraform as TF_VAR_* variables
infra: env package
	set -a; . <(sed 's/\r//g' .env); set +a; \
	export TF_VAR_alert_email=$${ALERT_EMAIL:?Set ALERT_EMAIL in .env}; \
	export TF_VAR_budget_limit_usd=$${BUDGET_LIMIT:-5}; \
	export TF_VAR_aws_region=$${AWS_REGION:-ap-southeast-2}; \
	cd iac && terraform init && terraform apply

# Clean up the infrastructure after the demo
destroy: env
	set -a; . <(sed 's/\r//g' .env); set +a; \
	export TF_VAR_alert_email=$${ALERT_EMAIL:?Set ALERT_EMAIL in .env}; \
	export TF_VAR_budget_limit_usd=$${BUDGET_LIMIT:-5}; \
	export TF_VAR_aws_region=$${AWS_REGION:-ap-southeast-2}; \
	cd iac && terraform destroy

# Offline training + F1 report
train:
	cd training && python train.py

# Upload model + metadata to the S3 model bucket
upload-model:
	cd training && python upload.py

# Sync the static dashboard to S3
deploy:
	./scripts/deploy_dashboard.sh

# Run the virtual devices replaying the dataset
# DEVICES: comma-separated ids (default all), SIM_DURATION: seconds (0 = forever)
SIM_DURATION ?= 0
simulate:
	cd simulator && python simulator.py --config devices.yaml --duration $(SIM_DURATION) $(if $(DEVICES),--devices $(DEVICES),)

# Tail the ingest function logs via CloudWatch
logs:
	aws logs tail /aws/lambda/ingest --follow

# pytest for the Lambda functions, the model contract and the simulator
test:
	cd lambdas/ingest && pytest
	cd lambdas/query && pytest
	cd training && pytest
	cd simulator && pytest

# Verify NFR-02 throughput against the deployed pipeline (needs IOT_ENDPOINT)
DURATION ?= 600
DEVICES ?=
verify-throughput:
	python scripts/verify_throughput.py --duration $(DURATION) $(if $(DEVICES),--devices $(DEVICES),)

# Remove local artifacts
clean:
	find . -name __pycache__ -type d -exec rm -rf {} + 2>/dev/null || true
	rm -rf training/*.joblib training/.pytest_cache lambdas/*/.pytest_cache
	rm -rf lambdas/*/.build lambdas/*/.build.zip
