# Raccourcis EdgeSLO
.PHONY: install test run-nominal run-all docker-build docker-up infra deploy demo clean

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

docker-up: docker-build  ## tout en local avec Docker
	docker compose -f deploy/docker/docker-compose.local.yml --env-file deploy/docker/.env up -d

infra:              ## crée les VM AWS (Terraform)
	terraform -chdir=deploy/terraform init && terraform -chdir=deploy/terraform apply -auto-approve

deploy:             ## installe et lance tout sur les machines (Ansible)
	cd deploy/ansible && ansible-galaxy collection install -r requirements.yml && ansible-playbook site.yml --ask-vault-pass

demo:               ## scénarios sur les machines déployées : make demo EDGE=ip CLOUD=ip
	python experiments/run_remote.py --edge $(EDGE) --cloud $(CLOUD) --scenario nominal --scenario cloud_down

clean:
	rm -rf reports/* data
