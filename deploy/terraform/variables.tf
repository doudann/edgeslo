variable "region" {
  type    = string
  default = "eu-west-3" # Paris
}

variable "instance_type" {
  type    = string
  default = "t3.small"
}

variable "ssh_public_key_path" {
  type    = string
  default = "~/.ssh/id_ed25519.pub"
}

variable "admin_cidr" {
  description = "Adresse IP autorisée en SSH / Grafana / Prometheus (ex : 41.202.x.x/32)"
  type        = string
}

variable "create_edge_vm" {
  description = "true = créer aussi une VM pour jouer le rôle de l'Edge (si pas de machine locale)"
  type        = bool
  default     = false
}

variable "edge_host" {
  description = "IP du nœud Edge s'il existe déjà (machine locale / IP fournie pour la démo)"
  type        = string
  default     = ""
}
