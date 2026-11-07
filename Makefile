.PHONY: env infra destroy train upload-model deploy simulate logs test clean

env:
	@test -f .env || cp .env.example .env

# Tao toan bo ha tang tren AWS (FR-11)
infra: env
	cd iac && terraform init && terraform apply

# Don sach ha tang sau demo (NFR-04)
destroy: env
	cd iac && terraform destroy

# Huan luyen offline + bao cao F1 (FR-10)
train:
	cd training && python train.py

# Tai model + metadata len S3 model bucket
upload-model:
	cd training && python upload.py

# Sync dashboard tinh len S3 (FR-09)
deploy:
	./scripts/deploy_dashboard.sh

# Chay cac thiet bi ao phat lai SKAB (FR-01)
simulate:
	cd simulator && python simulator.py --config devices.yaml

# Tail log ham ingest qua CloudWatch (NFR-05)
logs:
	aws logs tail /aws/lambda/ingest --follow

# pytest cho ca 3 ham Lambda
test:
	cd lambdas/ingest && pytest
	cd lambdas/query && pytest
	cd lambdas/retrain && pytest

# Xoa artifact cuc bo
clean:
	find . -name __pycache__ -type d -exec rm -rf {} + 2>/dev/null || true
	rm -rf training/*.joblib training/.pytest_cache lambdas/*/.pytest_cache
