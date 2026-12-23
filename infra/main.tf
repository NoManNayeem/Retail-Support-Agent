# The database. Render services are in ../render.yaml (Render's own infrastructure-as-code format).
#   export NEON_API_KEY=...   then   terraform init && terraform apply -var org_id=...
terraform {
  required_version = ">= 1.11"
  required_providers {
    neon = {
      source  = "neondatabase/neon"
      version = "0.19.0-beta.5" # beta: pin exactly, and run a plan before changing it
    }
  }
}

provider "neon" {}

variable "org_id" { type = string }

resource "neon_project" "support" {
  name      = "support-agent"
  org_id    = var.org_id
  region_id = "aws-ap-southeast-1" # Singapore: the closest region to Dhaka, and the same as Render

  pg_version                = 17    # the version the tests run on
  history_retention_seconds = 21600 # six hours, the most the free plan keeps

  lifecycle { prevent_destroy = true }
}

output "project_id" { value = neon_project.support.id }

# The connection string is not an output, so it never lands in state. Read it with:
#   neon connection-string --project-id "$(terraform output -raw project_id)"
