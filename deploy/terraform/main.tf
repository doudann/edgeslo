data "aws_ami" "ubuntu" {
  most_recent = true
  owners      = ["099720109477"] # Canonical
  filter {
    name   = "name"
    values = ["ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-*"]
  }
}

resource "aws_key_pair" "edgeslo" {
  key_name   = "edgeslo-key"
  public_key = file(pathexpand(var.ssh_public_key_path))
}

# Pare-feu Cloud : moindre privilège
resource "aws_security_group" "cloud" {
  name        = "edgeslo-cloud"
  description = "EdgeSLO cloud node"

  ingress {
    description = "SSH (administration)"
    from_port   = 22
    to_port     = 22
    protocol    = "tcp"
    cidr_blocks = [var.admin_cidr]
  }
  ingress {
    description = "Dashboard public + API d'ingestion (signée HMAC)"
    from_port   = 8000
    to_port     = 8000
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
  ingress {
    description = "Grafana / Prometheus (admin seulement)"
    from_port   = 3000
    to_port     = 3000
    protocol    = "tcp"
    cidr_blocks = [var.admin_cidr]
  }
  ingress {
    from_port   = 9090
    to_port     = 9090
    protocol    = "tcp"
    cidr_blocks = [var.admin_cidr]
  }
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_instance" "cloud" {
  ami                    = data.aws_ami.ubuntu.id
  instance_type          = var.instance_type
  key_name               = aws_key_pair.edgeslo.key_name
  vpc_security_group_ids = [aws_security_group.cloud.id]
  root_block_device {
    volume_size = 20
    encrypted   = true
  }
  metadata_options { http_tokens = "required" } # IMDSv2
  tags = { Name = "edgeslo-cloud", Project = "EdgeSLO" }
}

# VM Edge optionnelle (rôle de passerelle si on n'a pas de machine sur site)
resource "aws_security_group" "edge" {
  count       = var.create_edge_vm ? 1 : 0
  name        = "edgeslo-edge"
  description = "EdgeSLO edge node"
  ingress {
    from_port   = 22
    to_port     = 22
    protocol    = "tcp"
    cidr_blocks = [var.admin_cidr]
  }
  ingress {
    description = "Metriques Edge pour le Prometheus Cloud"
    from_port   = 8080
    to_port     = 9101
    protocol    = "tcp"
    cidr_blocks = ["${aws_instance.cloud.public_ip}/32", var.admin_cidr]
  }
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_instance" "edge" {
  count                  = var.create_edge_vm ? 1 : 0
  ami                    = data.aws_ami.ubuntu.id
  instance_type          = "t3.micro" # ressources Edge limitées
  key_name               = aws_key_pair.edgeslo.key_name
  vpc_security_group_ids = [aws_security_group.edge[0].id]
  metadata_options { http_tokens = "required" }
  tags = { Name = "edgeslo-edge", Project = "EdgeSLO" }
}

locals {
  edge_ip = var.create_edge_vm ? aws_instance.edge[0].public_ip : var.edge_host
}

# Inventaire Ansible généré automatiquement
resource "local_file" "inventory" {
  lifecycle {
    precondition {
      condition     = var.create_edge_vm || var.edge_host != ""
      error_message = "Mettre create_edge_vm = true, ou donner edge_host (IP de la machine Edge)."
    }
  }
  filename = "${path.module}/../ansible/inventory.ini"
  content  = <<-EOT
    [cloud]
    cloud-node ansible_host=${aws_instance.cloud.public_ip} ansible_user=ubuntu

    [edge]
    edge-node ansible_host=${local.edge_ip} ansible_user=ubuntu
  EOT
}
