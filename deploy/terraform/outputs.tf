output "cloud_ip" { value = aws_instance.cloud.public_ip }
output "edge_ip" { value = local.edge_ip }
output "dashboard_url" { value = "http://${aws_instance.cloud.public_ip}:8000" }
output "grafana_url" { value = "http://${aws_instance.cloud.public_ip}:3000" }
