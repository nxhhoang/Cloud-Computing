terraform {
  required_version = ">= 1.5.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }

  # TODO: remote state de ca nhom cung lam khong xung dot
  # backend "s3" {
  #   bucket       = "skab-tfstate-<suffix>"
  #   key          = "skab-anomaly/terraform.tfstate"
  #   region       = "ap-southeast-1"
  #   use_lockfile = true
  # }
}

provider "aws" {
  region = var.aws_region
}
