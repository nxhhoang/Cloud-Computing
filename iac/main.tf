# Wire up all infrastructure modules - diagram in report/text/system-architecture.tex.
# Dependency order: storage -> notify -> lambda -> (api, iot, schedule); budget is standalone.
# Before running: ./scripts/package_lambdas.sh (creates lambdas/*/.build for archive_file).

locals {
  # suffix = explicit variable, or a random 4-byte hex from random_id when empty
  suffix = var.suffix != "" ? var.suffix : random_id.bucket_suffix.hex
}

resource "random_id" "bucket_suffix" {
  byte_length = 4
}

module "storage" {
  source = "./modules/storage"
  suffix = local.suffix
}

module "notify" {
  source      = "./modules/notify"
  alert_email = var.alert_email
}

module "lambda" {
  source = "./modules/lambda"

  table_readings  = module.storage.table_readings
  table_anomalies = module.storage.table_anomalies
  table_devices   = module.storage.table_devices

  table_readings_arn  = module.storage.table_readings_arn
  table_anomalies_arn = module.storage.table_anomalies_arn
  table_devices_arn    = module.storage.table_devices_arn

  raw_bucket   = module.storage.raw_bucket
  model_bucket = module.storage.model_bucket

  alert_topic_arn    = module.notify.topic_arn
  stale_after_seconds = var.sim_interval_seconds * 2
}

module "api" {
  source = "./modules/api"

  stage         = var.api_stage
  function_name = module.lambda.query_function_name
  function_arn  = module.lambda.query_function_arn
}

module "iot" {
  source = "./modules/iot"

  device_ids           = var.device_ids
  ingest_function_name = module.lambda.ingest_function_name
  ingest_function_arn  = module.lambda.ingest_function_arn
}

module "schedule" {
  source = "./modules/schedule"

  schedule_expression  = var.retrain_schedule
  retrain_function_arn = module.lambda.retrain_function_arn
}

module "budget" {
  source = "./modules/budget"

  limit_usd   = var.budget_limit_usd
  alert_email = var.alert_email
}
