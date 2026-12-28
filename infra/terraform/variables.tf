# ─── Variables ───────────────────────────────────────────────────────────────

variable "aws_region" {
  default = "ap-south-1"
}

variable "project" {
  default = "research-agent"
}

variable "app_image" {
  description = "ECR image URI for the main app"
}

variable "pyrit_image" {
  description = "ECR image URI for the PyRIT dashboard"
}

variable "tensorzero_image" {
  description = "ECR image URI for TensorZero gateway sidecar"
  default     = "placeholder"
}

variable "api_key" {
  description = "API key for authenticating requests to the research agent"
  sensitive   = true
  default     = ""
}

variable "gemini_api_key" {
  description = "Gemini API key from Google AI Studio (TensorZero primary model). Pass with TF_VAR_gemini_api_key."
  sensitive   = true
  default     = "REPLACE_ME"
}

variable "groq_api_key" {
  description = "Groq API key (TensorZero fallback model). Pass with TF_VAR_groq_api_key."
  sensitive   = true
  default     = "REPLACE_ME"
}

variable "langsmith_api_key" {
  description = "LangSmith API key. Pass with TF_VAR_langsmith_api_key."
  sensitive   = true
  default     = "REPLACE_ME"
}

variable "pyrit_allowed_cidrs" {
  description = "Who may open the PyRIT dashboard (port 8001). Restrict this to your own IP, e.g. [\"203.0.113.7/32\"]."
  type        = list(string)
  default     = ["0.0.0.0/0"]
}

variable "app_desired_count" {
  description = "Initial number of app ECS tasks"
  default     = 1
}

variable "app_min_capacity" {
  description = "Minimum number of app ECS tasks for auto-scaling"
  default     = 1
}

variable "app_max_capacity" {
  description = "Maximum number of app ECS tasks for auto-scaling"
  default     = 5
}

variable "app_cpu" {
  description = "CPU units for app task (1024 = 1 vCPU)"
  default     = "2048"
}

variable "app_memory" {
  description = "Memory in MB for app task"
  default     = "4096"
}

variable "db_instance_class" {
  description = "RDS instance class"
  default     = "db.t3.micro"
}

variable "db_multi_az" {
  description = "Enable RDS Multi-AZ for high availability"
  default     = false
}

variable "redis_node_type" {
  description = "ElastiCache node type"
  default     = "cache.t3.micro"
}

variable "redis_num_cache_nodes" {
  description = "Number of Redis cache nodes"
  default     = 1
}

variable "log_retention_days" {
  description = "CloudWatch log retention in days"
  default     = 7
}

variable "cpu_scale_target" {
  description = "Target CPU utilization percentage for auto-scaling"
  default     = 70
}

variable "acm_certificate_arn" {
  description = "ACM certificate ARN for HTTPS. Leave empty to use HTTP only."
  default     = ""
}

# ─── Data & Locals ────────────────────────────────────────────────────────────

data "aws_availability_zones" "available" {}

locals {
  azs          = slice(data.aws_availability_zones.available.names, 0, 2)
  https_enabled = var.acm_certificate_arn != ""
}

variable "enable_vpc_endpoints" {
  description = "Private interface endpoints for AWS APIs. Billed hourly per AZ; tasks can also use their public IPs."
  type        = bool
  default     = true
}

variable "pyrit_desired_count" {
  description = "Always-on PyRIT dashboard tasks. 0 switches the dashboard off (the weekly run still works)."
  default     = 1
}

variable "db_backup_days" {
  description = "RDS automated backup retention. AWS Free plan accounts may reject long retention."
  default     = 7
}
