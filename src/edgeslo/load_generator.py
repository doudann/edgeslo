"""Générateur de charge : simule N capteurs IoT qui publient sur le broker MQTT Edge.

Chaque événement porte :
  event_id  identifiant unique (sert à détecter pertes et doublons)
  t_gen     instant de la mesure par le capteur
  t_pub     instant de publication MQTT  -> T_capteur = t_pub - t_gen

Les N capteurs sont multiplexés sur quelques connexions MQTT (option
--connections) pour ne pas créer 100 threads réseau.
Le journal des envois (sent.csv) est la vérité terrain pour calculer les pertes.

Exemple :
  python -m edgeslo.load_generator --clients 100 --rate 1 --duration 60 \
      --broker localhost:1883 --out data/sent.csv
"""
from __future__ import annotations

import argparse
import csv
import random
import threading
import time
import uuid

import paho.mqtt.client as mqtt

from .common import dumps, now, setup_logging

log = setup_logging("load")


class Connection(threading.Thread):
    def __init__(self, idx: int, host: str, port: int, sensors: list[str],
                 rate: float, duration: float, sensor_delay_ms: float,
                 start_at: float):
        super().__init__(daemon=True)
        self.sensors = sensors
        self.rate = rate
        self.duration = duration
        self.sensor_delay_ms = sensor_delay_ms
        self.start_at = start_at
        self.sent: list[tuple[str, str, int, float]] = []
        self.publish_errors = 0
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                                  client_id=f"loadgen-{idx}-{uuid.uuid4().hex[:6]}")
        # Les messages QoS 1 publiés pendant une coupure du broker restent en
        # file côté client et partent à la reconnexion.
        self.client.max_queued_messages_set(0)  # 0 = illimité
        self.client.reconnect_delay_set(min_delay=1, max_delay=4)
        self.client.connect_async(host, port, keepalive=30)
        self.client.loop_start()

    def run(self) -> None:
        period = 1.0 / self.rate
        seq = 0
        # décalage aléatoire de chaque capteur dans la période (lissage)
        offsets = {s: random.random() * period for s in self.sensors}
        end = self.start_at + self.duration
        tick = self.start_at
        while tick < end:
            for sensor in sorted(self.sensors, key=offsets.get):
                target = tick + offsets[sensor]
                delay = target - now()
                if delay > 0:
                    time.sleep(delay)
                t_gen = now() - random.uniform(0, self.sensor_delay_ms) / 1000.0
                event = {
                    "event_id": uuid.uuid4().hex,
                    "sensor_id": sensor,
                    "seq": seq,
                    "value": round(random.gauss(25, 8), 2),
                    # données sensibles : position précise, filtrée par l'Edge
                    "lat": round(3.8480 + random.uniform(-0.01, 0.01), 6),
                    "lon": round(11.5021 + random.uniform(-0.01, 0.01), 6),
                    "t_gen": t_gen,
                }
                event["t_pub"] = now()
                info = self.client.publish(f"sensors/{sensor}/telemetry",
                                           dumps(event), qos=1)
                if info.rc not in (mqtt.MQTT_ERR_SUCCESS, mqtt.MQTT_ERR_NO_CONN,
                                   mqtt.MQTT_ERR_QUEUE_SIZE):
                    self.publish_errors += 1
                self.sent.append((event["event_id"], sensor, seq, t_gen))
            seq += 1
            tick += period

    def close(self, flush_s: float = 10.0) -> None:
        deadline = now() + flush_s
        # laisse partir les messages encore en file
        while now() < deadline and self.client._out_messages:  # noqa: SLF001
            time.sleep(0.1)
        self.client.loop_stop()
        self.client.disconnect()


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--broker", default="localhost:1883")
    p.add_argument("--clients", type=int, default=100, help="nombre de capteurs simulés")
    p.add_argument("--connections", type=int, default=10)
    p.add_argument("--rate", type=float, default=1.0, help="événements/s par capteur")
    p.add_argument("--duration", type=float, default=60.0, help="durée (s)")
    p.add_argument("--sensor-delay-ms", type=float, default=3.0,
                   help="temps d'acquisition simulé du capteur (max, ms)")
    p.add_argument("--out", default="data/sent.csv")
    args = p.parse_args()

    host, _, port = args.broker.partition(":")
    sensors = [f"sensor-{i:03d}" for i in range(args.clients)]
    groups = [sensors[i::args.connections] for i in range(args.connections)]
    start_at = now() + 1.5  # laisse le temps aux connexions de s'établir
    conns = [Connection(i, host, int(port or 1883), g, args.rate, args.duration,
                        args.sensor_delay_ms, start_at)
             for i, g in enumerate(groups) if g]
    log.info("%d capteurs, %d connexions, %.1f ev/s au total, %.0f s",
             args.clients, len(conns), args.clients * args.rate, args.duration)
    for c in conns:
        c.start()
    for c in conns:
        c.join()
    for c in conns:
        c.close()

    rows = sorted((r for c in conns for r in c.sent), key=lambda r: r[3])
    import os
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["event_id", "sensor_id", "seq", "t_gen"])
        w.writerows(rows)
    log.info("%d événements envoyés, %d erreurs de publication -> %s",
             len(rows), sum(c.publish_errors for c in conns), args.out)


if __name__ == "__main__":
    main()
