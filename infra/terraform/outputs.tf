output "cluster_name" {
  value = aws_eks_cluster.platform.name
}

output "lake_bucket" {
  value = aws_s3_bucket.lake.bucket
}

output "fares_kafka_arn" {
  value = aws_msk_serverless_cluster.fares.arn
}
