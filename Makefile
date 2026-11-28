.PHONY: env package infra destroy train upload-model deploy simulate logs test clean

env:
	@test -f .env || cp .env.example .env

# Package the 3 Lambda functions into .build (Terraform zips from these directories)
package:
	./scripts/package_lambdas.sh

# Create the whole infrastructure on AWS (FR-11) - packaging runs first
infra: env package
	cd iac && terraform init && terraform apply

# Clean up the infrastructure after the demo (NFR-04)
destroy: env
	cd iac && terraform destroy

# Offline training + F1 report (FR-10)
train:
	cd training && python train.py

# Upload model + metadata to the S3 model bucket
upload-model:
	cd training && python upload.py

# Sync the static dashboard to S3 (FR-09)
deploy:
	./scripts/deploy_dashboard.sh

# Run the virtual devices replaying SKAB (FR-01)
simulate:
	cd simulator && python simulator.py --config devices.yaml

# Tail the ingest function logs via CloudWatch (NFR-05)
logs:
	aws logs tail /aws/lambda/ingest --follow

# pytest for all 3 Lambda functions
test:
	cd lambdas/ingest && pytest
	cd lambdas/query && pytest
	cd lambdas/retrain && pytest

# Remove local artifacts
clean:
	find . -name __pycache__ -type d -exec rm -rf {} + 2>/dev/null || true
	rm -rf training/*.joblib training/.pytest_cache lambdas/*/.pytest_cache
	rm -rf lambdas/*/.build lambdas/*/.build.zip
