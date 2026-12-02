"""Orchestrateur pour la DÉMO LIVE sur les machines déployées (IP fournies).

Même scénarios que run_local.py, mais :
  - la charge tourne sur le nœud Edge (conteneur loadgen, à côté du broker)
  - les pannes WAN / stockage passent par les API de l'émulateur WAN et de
    la passerelle ; les pannes Cloud / broker / Edge par `docker stop/start`
    via SSH (option --netem pour utiliser le vrai tc netem à la place de
    l'émulateur pour wan_delay_loss)
  - les données sont rapatriées par HTTP (Cloud) et scp (Edge)

  export ADMIN_TOKEN=...            # même valeur que dans le vault
  python experiments/run_remote.py --edge 203.0.113.20 --cloud 203.0.113.10 \
         --scenario nominal --scenario cloud_down
"""
from __future__ import annotations

import argparse
import os
import subprocess
from pathlib import Path

import httpx
import yaml

from run_local import ROOT, run_scenario

COMPOSE = "cd /opt/edgeslo/deploy/docker && sudo docker compose --env-file .env"


class RemoteLoad:
    def __init__(self, proc, stack, sent_csv):
        self.proc, self.stack, self.sent_csv = proc, stack, sent_csv

    def wait(self):
        self.proc.wait()

    def after(self):
        self.stack.scp_from_volume("sent.csv", self.sent_csv)


def make_stack_factory(a):
    class RemoteStack:
        def __init__(self, run_dir: Path, wan_rate_kbps: float):
            self.run_dir = run_dir
            (run_dir / "logs").mkdir(parents=True, exist_ok=True)
            (run_dir / "data" / "edge").mkdir(parents=True, exist_ok=True)
            self.resources: list = []
            self.token = os.environ["ADMIN_TOKEN"]
            self.wan_rate = wan_rate_kbps

        # ---- utilitaires ----
        def ssh(self, host: str, cmd: str, check=True) -> str:
            r = subprocess.run(["ssh", "-o", "StrictHostKeyChecking=no", "-i", a.key,
                                f"{a.user}@{host}", cmd], capture_output=True, text=True)
            if check and r.returncode:
                raise RuntimeError(f"{host}: {cmd}\n{r.stderr}")
            return r.stdout

        def scp_from_volume(self, name: str, dest: Path) -> None:
            self.ssh(a.edge, f"sudo docker cp edgeslo-edge-gateway:/data/{name} /tmp/{Path(name).name} "
                             f"&& sudo chmod 644 /tmp/{Path(name).name}", check=False)
            subprocess.run(["scp", "-o", "StrictHostKeyChecking=no", "-i", a.key,
                            f"{a.user}@{a.edge}:/tmp/{Path(name).name}", str(dest)], check=False)

        def http(self, method, url, **kw):
            return httpx.request(method, url, headers={"X-Admin-Token": self.token},
                                 timeout=10, **kw)

        # ---- cycle de vie ----
        def up(self):
            # repartir d'un état propre : files et base vidées
            self.ssh(a.edge, f"{COMPOSE} -f docker-compose.edge.yml down -v && "
                             f"{COMPOSE} -f docker-compose.edge.yml up -d")
            self.http("POST", f"http://{a.cloud}:8000/admin/reset")
            self.wan(delay_ms=0, loss_pct=0, down=False, rate_kbps=self.wan_rate)
            # Les horodatages des événements viennent de l'horloge de l'Edge ; ceux des
            # pannes, de ce poste. On mesure l'écart pour remettre les pannes à l'heure Edge.
            import time
            t0 = time.time()
            edge_t = float(self.ssh(a.edge, "date +%s.%N"))
            self.clock_offset = edge_t - (t0 + time.time()) / 2
            print(f"  écart d'horloge Edge - poste : {self.clock_offset:+.2f} s")
            time.sleep(5)

        def down(self):
            pass

        def sample_resources(self):
            pass  # sur la démo : node-exporter + Grafana

        def wan(self, **cfg):
            self.http("POST", f"http://{a.edge}:8080/_wan/config", json=cfg)

        def docker(self, host, action, container):
            self.ssh(host, f"sudo docker {action} {container}")

        def apply(self, f):
            t, p = f["type"], f.get("params", {})
            if t == "wan_delay_loss" and a.netem:
                self.ssh(a.edge, f"sudo tc qdisc add dev {a.iface} root netem "
                                 f"delay {p['delay_ms']}ms loss {p['loss_pct']}%")
            elif t == "wan_delay_loss":
                self.wan(**p)
            elif t == "wan_down":
                self.wan(down=True)
            elif t == "cloud_down":
                self.docker(a.cloud, "stop", "edgeslo-cloud-api")
            elif t == "broker_down":
                self.docker(a.edge, "stop", "edgeslo-mosquitto")
            elif t == "edge_restart":
                self.docker(a.edge, "kill", "edgeslo-edge-gateway")
            elif t == "edge_storage_full":
                self.http("POST", f"http://{a.edge}:9101/admin/capacity",
                          params={"max_queue": p["max_queue"]})

        def revert(self, f):
            t = f["type"]
            if t == "wan_delay_loss" and a.netem:
                self.ssh(a.edge, f"sudo tc qdisc del dev {a.iface} root", check=False)
            elif t == "wan_delay_loss":
                self.wan(delay_ms=0, loss_pct=0)
            elif t == "wan_down":
                self.wan(down=False)
            elif t == "cloud_down":
                self.docker(a.cloud, "start", "edgeslo-cloud-api")
            elif t == "broker_down":
                self.docker(a.edge, "start", "edgeslo-mosquitto")
            elif t == "edge_restart":
                self.docker(a.edge, "start", "edgeslo-edge-gateway")
            elif t == "edge_storage_full":
                self.http("POST", f"http://{a.edge}:9101/admin/capacity",
                          params={"max_queue": 200000})

        def backlog(self):
            try:
                return httpx.get(f"http://{a.edge}:9101/health", timeout=3).json()["backlog"]
            except (httpx.HTTPError, KeyError, ValueError):
                return None

        def start_load(self, cfg, sent_csv):
            cmd = (f"{COMPOSE} -f docker-compose.edge.yml run --rm loadgen "
                   f"--clients {cfg['clients']} --rate {cfg['rate']} --duration {cfg['duration']}")
            proc = subprocess.Popen(["ssh", "-o", "StrictHostKeyChecking=no", "-i", a.key,
                                     f"{a.user}@{a.edge}", cmd],
                                    stdout=open(self.run_dir / "logs" / "load.log", "w", encoding="utf-8"),
                                    stderr=subprocess.STDOUT)
            return RemoteLoad(proc, self, sent_csv)

        def export_events(self):
            return self.http("GET", f"http://{a.cloud}:8000/api/export.csv").text

        def collect(self):
            d = self.run_dir / "data" / "edge"
            self.scp_from_volume("edge/edge_drops.csv", d / "edge_drops.csv")
            self.scp_from_volume("edge/edge_downtime.csv", d / "edge_downtime.csv")

    return RemoteStack


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--edge", required=True, help="IP du nœud Edge")
    p.add_argument("--cloud", required=True, help="IP du nœud Cloud")
    p.add_argument("--user", default="ubuntu")
    p.add_argument("--key", default=os.path.expanduser("~/.ssh/id_ed25519"))
    p.add_argument("--netem", action="store_true", help="vrai tc netem pour wan_delay_loss")
    p.add_argument("--iface", default="eth0")
    p.add_argument("--scenario", action="append")
    p.add_argument("--all", action="store_true")
    p.add_argument("--duration", type=float)
    p.add_argument("--out", default=str(ROOT / "reports" / "remote"))
    a = p.parse_args()
    conf = yaml.safe_load(open(ROOT / "experiments/scenarios.yaml", encoding="utf-8"))
    names = list(conf["scenarios"]) if a.all else (a.scenario or ["nominal"])
    factory = make_stack_factory(a)
    for n in names:
        run_scenario(n, conf["scenarios"][n], conf["defaults"], Path(a.out), a.duration,
                     stack_factory=factory)


if __name__ == "__main__":
    main()
