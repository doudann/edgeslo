terraform {
  required_version = ">= 1.5"
  required_providers {
    aws   = { source = "hashicorp/aws", version = "~> 5.0" }
    local = { source = "hashicorp/local", version = "~> 2.5" }
  }
}

provider "aws" {
  region = var.region
  # Les clés AWS fournies par l'enseignant sont lues depuis l'environnement
  # (AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY) : jamais dans le dépôt.
}
