terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.0"
    }
  }
  backend "s3" {
    bucket         = "research-agent-tfstate-aps1"
    key            = "terraform.tfstate"
    region         = "ap-south-1"
    use_lockfile   =  true
    encrypt        = true
  }
}

provider "aws" {
  region = var.aws_region
}
