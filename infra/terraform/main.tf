# The shared ML platform on AWS: EKS for training and serving (spot node group for training), MSK for the
# fare-snapshot topic, S3 for the offline store and model artifacts. Validated in CI; not applied from here.

terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.70"
    }
  }
}

provider "aws" {
  region = var.region
}

locals {
  name = "ml-platform-${var.environment}"
  tags = { system = "ml-platform", environment = var.environment, owner = "ml-platform-team" }
}

resource "aws_s3_bucket" "lake" {
  bucket = "${local.name}-lake"
  tags   = local.tags
}

resource "aws_s3_bucket_versioning" "lake" {
  bucket = aws_s3_bucket.lake.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "lake" {
  bucket = aws_s3_bucket.lake.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "aws:kms"
    }
  }
}

resource "aws_s3_bucket_public_access_block" "lake" {
  bucket                  = aws_s3_bucket.lake.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_iam_role" "cluster" {
  name = "${local.name}-cluster"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = { Service = "eks.amazonaws.com" }, Action = "sts:AssumeRole" }]
  })
  tags = local.tags
}

resource "aws_iam_role_policy_attachment" "cluster" {
  role       = aws_iam_role.cluster.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonEKSClusterPolicy"
}

resource "aws_eks_cluster" "platform" {
  name     = local.name
  role_arn = aws_iam_role.cluster.arn
  version  = var.kubernetes_version
  vpc_config {
    subnet_ids              = var.private_subnet_ids
    endpoint_public_access  = false
    endpoint_private_access = true
  }
  tags       = local.tags
  depends_on = [aws_iam_role_policy_attachment.cluster]
}

resource "aws_iam_role" "nodes" {
  name = "${local.name}-nodes"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = { Service = "ec2.amazonaws.com" }, Action = "sts:AssumeRole" }]
  })
  tags = local.tags
}

resource "aws_iam_role_policy_attachment" "nodes" {
  for_each = toset([
    "arn:aws:iam::aws:policy/AmazonEKSWorkerNodePolicy",
    "arn:aws:iam::aws:policy/AmazonEKS_CNI_Policy",
    "arn:aws:iam::aws:policy/AmazonEC2ContainerRegistryReadOnly",
  ])
  role       = aws_iam_role.nodes.name
  policy_arn = each.value
}

# Serving: on-demand, sized for p99 latency.
resource "aws_eks_node_group" "serving" {
  cluster_name    = aws_eks_cluster.platform.name
  node_group_name = "serving"
  node_role_arn   = aws_iam_role.nodes.arn
  subnet_ids      = var.private_subnet_ids
  capacity_type   = "ON_DEMAND"
  instance_types  = ["m7i.xlarge"]
  scaling_config {
    min_size     = 2
    desired_size = 3
    max_size     = 12
  }
  labels     = { workload = "serving" }
  tags       = local.tags
  depends_on = [aws_iam_role_policy_attachment.nodes]
}

# Training: spot, tainted so only training pods land here; jobs checkpoint and restart on preemption.
resource "aws_eks_node_group" "training" {
  cluster_name    = aws_eks_cluster.platform.name
  node_group_name = "training-spot"
  node_role_arn   = aws_iam_role.nodes.arn
  subnet_ids      = var.private_subnet_ids
  capacity_type   = "SPOT"
  instance_types  = ["c7i.4xlarge", "c6i.4xlarge", "m7i.4xlarge"]
  scaling_config {
    min_size     = 0
    desired_size = 0
    max_size     = var.training_max_nodes
  }
  taint {
    key    = "workload"
    value  = "training"
    effect = "NO_SCHEDULE"
  }
  labels     = { workload = "training" }
  tags       = local.tags
  depends_on = [aws_iam_role_policy_attachment.nodes]
}

resource "aws_msk_serverless_cluster" "fares" {
  cluster_name = "${local.name}-fares"
  vpc_config {
    subnet_ids         = var.private_subnet_ids
    security_group_ids = var.msk_security_group_ids
  }
  client_authentication {
    sasl {
      iam {
        enabled = true
      }
    }
  }
  tags = local.tags
}

resource "aws_budgets_budget" "per_contract" {
  for_each     = var.contract_budgets_eur
  name         = "${local.name}-${each.key}"
  budget_type  = "COST"
  limit_amount = tostring(each.value)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"
  cost_filter {
    name   = "TagKeyValue"
    values = [format("user:contract$%s", each.key)]
  }
  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 80
    threshold_type             = "PERCENTAGE"
    notification_type          = "FORECASTED"
    subscriber_email_addresses = [var.budget_alert_email]
  }
}
