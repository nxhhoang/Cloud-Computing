# Ghep cac module ha tang - so do trong report/text/system-architecture.tex
# Moi module chua TODO chi tiet resource can tao.

module "storage" {
  source = "./modules/storage"
  # TODO: bien bucket name suffix
}

module "notify" {
  source   = "./modules/notify"
  # TODO: alert_email var
}

module "iot" {
  source = "./modules/iot"
  # TODO: topic rule chuyen tiep sang lambda ingest (FR-02)
}

module "lambda" {
  source = "./modules/lambda"
  # TODO: 3 ham ingest/query/retrain + IAM role least-privilege (NFR-03)
}

module "api" {
  source = "./modules/api"
  # TODO: REST routes theo docs/API.md (FR-08)
}

module "schedule" {
  source = "./modules/schedule"
  # TODO: EventBridge + Step Functions cho retrain (FR-12)
}

module "budget" {
  source = "./modules/budget"
  # TODO: budget alert qua SNS (NFR-04)
}
