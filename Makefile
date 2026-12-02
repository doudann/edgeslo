# Raccourcis EdgeSLO
.PHONY: install test run-nominal run-all docker-build docker-up docker-up-desktop docker-down infra deploy demo clean

install:            ## dépendances Python
	pip install -r requirements.txt

test:               ## tests unitaires
	pytest -q

run-nominal:        ## exécution locale, régime nominal
	python experiments/run_local.py --scenario nominal

run-all:            ## les 7 scénarios en local (~15 min)
	python experiments/run_local.py --all

docker-build:
	docker build -t edgeslo:latest -f deploy/docker/Dockerfile .

docker-up: docker-build  ## tout en local avec Docker (Linux)
	docker compose -f deploy/docker/docker-compose.local.yml --env-file deploy/docker/.env up -d

docker-up-desktop: docker-build  ## tout en local avec Docker Desktop (Windows / macOS)
	docker compose -f deploy/docker/docker-compose.local.yml -f deploy/docker/docker-compose.desktop.yml --env-file deploy/docker/.env up -d

docker-down:
	docker compose -f deploy/docker/docker-compose.local.yml -f deploy/docker/docker-compose.desktop.yml --env-file deploy/docker/.env down

infra:              ## crée les VM AWS (Terraform)
	terraform -chdir=deploy/terraform init && terraform -chdir=deploy/terraform apply -auto-approve

deploy:             ## installe et lance tout sur les machines (Ansible)
	cd deploy/ansible && ansible-galaxy collection install -r requirements.yml && ansible-playbook site.yml --ask-vault-pass

demo:               ## scénarios sur les machines déployées : make demo EDGE=ip CLOUD=ip
	python experiments/run_remote.py --edge $(EDGE) --cloud $(CLOUD) --scenario nominal --scenario cloud_down

clean:
	rm -rf reports/* data
