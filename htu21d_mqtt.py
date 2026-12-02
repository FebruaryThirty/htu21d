#!/usr/bin/env python3
"""
htu21d.py — Capteur de température et d'humidité HTU21D vers Home Assistant

Lit le capteur HTU21D (bus I2C du Raspberry Pi) et publie ses mesures en
MQTT, avec l'annonce automatique (discovery) de Home Assistant.

Les topics et identifiants sont ceux de la version précédente : Home
Assistant garde donc les mêmes entités et leur historique.

Identifiants MQTT : ~/.cred/cred_htu21d.json
({"user": "...", "passw": "..."}).

Lancé par systemd : mqtt-htu21d.service.
"""

import json
import logging
import signal
import sys
import time
from collections import deque
from pathlib import Path

import paho.mqtt.client as mqtt
import smbus2

log = logging.getLogger("htu21d")


# ============================================================================
# Configuration
# ============================================================================

BROKER = "192.168.1.10"
PORT = 1883
CREDENTIALS = Path.home() / ".cred" / "cred_htu21d.json"

# Une mesure toutes les MEASURE_INTERVAL_S secondes. Une valeur est publiée dès
# qu'elle a bougé d'au moins son seuil (mais pas plus d'une fois par délai
# minimum), et de toute façon au moins une fois toutes les
# MAX_PUBLISH_INTERVAL_S (pour que Home Assistant voie le capteur vivant).
MEASURE_INTERVAL_S = 2
MAX_PUBLISH_INTERVAL_S = 60
TEMPERATURE_THRESHOLD = 0.1         # °C
TEMPERATURE_MIN_INTERVAL_S = 0
# L'humidité oscille de ±0,2 % même au repos : un seuil la ferait publier à
# chaque mesure. Seuil nul = publiée toutes les HUMIDITY_MIN_INTERVAL_S.
HUMIDITY_THRESHOLD = 0.0            # %
HUMIDITY_MIN_INTERVAL_S = 10

# Moyenne glissante sur les dernières mesures, pour que le bruit du capteur
# (quelques centièmes de degré) ne déclenche pas de publications à lui seul.
SMOOTHING_SAMPLES = 3

I2C_BUS = 1
HTU21D_ADDRESS = 0x40

# Commandes du capteur (mode « hold master » : le capteur retient
# l'horloge I2C pendant la mesure).
CMD_TEMPERATURE = 0xE3
CMD_HUMIDITY = 0xE5

# Temps de mesure maximal (fiche technique : 50 ms en 14 bits).
MEASURE_DELAY_S = 0.1

BASE_TOPIC = "raspberry/htu21d"
STATUS_TOPIC = f"{BASE_TOPIC}/status"
TEMPERATURE_TOPIC = f"{BASE_TOPIC}/temperature"
HUMIDITY_TOPIC = f"{BASE_TOPIC}/humidity"

DEVICE = {
    "identifiers": ["raspberry_htu21d"],
    "name": "HTU21D",
    "manufacturer": "HTU",
    "model": "HTU21D",
    # Le capteur est branché sur le Raspberry Pi.
    "via_device": "raspberry_gateway",
}

SENSORS = (
    # topic de découverte, identifiant, nom, topic d'état, unité, classe
    ("homeassistant/sensor/raspberry_htu21d_temperature/config",
     "raspberry_htu21d_temperature", "Température", TEMPERATURE_TOPIC,
     "°C", "temperature"),
    ("homeassistant/sensor/raspberry_htu21d_humidity/config",
     "raspberry_htu21d_humidity", "Humidité", HUMIDITY_TOPIC,
     "%", "humidity"),
)


# ============================================================================
# Capteur
# ============================================================================

class SensorError(Exception):
    """Mesure illisible (erreur I2C ou somme de contrôle fausse)."""


def crc8(data):
    """CRC du HTU21D : polynôme x^8 + x^5 + x^4 + 1 (0x31), départ à 0."""
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ 0x31) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


def read_raw(bus, command):
    """Lance une mesure et renvoie sa valeur brute sur 16 bits."""
    bus.i2c_rdwr(smbus2.i2c_msg.write(HTU21D_ADDRESS, [command]))
    time.sleep(MEASURE_DELAY_S)

    message = smbus2.i2c_msg.read(HTU21D_ADDRESS, 3)
    bus.i2c_rdwr(message)
    msb, lsb, checksum = list(message)

    if crc8([msb, lsb]) != checksum:
        raise SensorError("somme de contrôle incorrecte")

    # Les deux bits de poids faible indiquent l'état, pas la mesure.
    return ((msb << 8) | lsb) & 0xFFFC


def read_temperature(bus):
    """Température en °C (formule de la fiche technique)."""
    return -46.85 + 175.72 * read_raw(bus, CMD_TEMPERATURE) / 65536.0


def read_humidity(bus):
    """Humidité relative en %, bornée à 0–100."""
    humidity = -6.0 + 125.0 * read_raw(bus, CMD_HUMIDITY) / 65536.0
    return max(0.0, min(100.0, humidity))


class Channel:
    """Une grandeur mesurée : moyenne glissante et décision de publier."""

    def __init__(self, topic, threshold, min_interval):
        self.topic = topic
        self.threshold = threshold
        self.min_interval = min_interval
        self.samples = deque(maxlen=SMOOTHING_SAMPLES)
        self.published = None
        self.published_at = float("-inf")

    def update(self, client, value, now):
        self.samples.append(value)
        value = sum(self.samples) / len(self.samples)
        elapsed = now - self.published_at
        changed = self.published is None or abs(value - self.published) >= self.threshold

        if (changed and elapsed >= self.min_interval) or elapsed >= MAX_PUBLISH_INTERVAL_S:
            client.publish(self.topic, f"{value:.2f}", retain=True)
            self.published = value
            self.published_at = now


# ============================================================================
# MQTT
# ============================================================================

def announce(client):
    """Déclare les deux capteurs à Home Assistant et se signale en ligne."""
    for topic, unique_id, name, state_topic, unit, device_class in SENSORS:
        config = {
            "name": name,
            "unique_id": unique_id,
            "state_topic": state_topic,
            "unit_of_measurement": unit,
            "device_class": device_class,
            "state_class": "measurement",
            "availability_topic": STATUS_TOPIC,
            "payload_available": "online",
            "payload_not_available": "offline",
            "device": DEVICE,
        }
        client.publish(topic, json.dumps(config), retain=True)

    client.publish(STATUS_TOPIC, "online", retain=True)


def on_connect(client, userdata, flags, reason_code, properties=None):
    if reason_code.is_failure:
        log.error("Connexion MQTT refusée : %s", reason_code)
        return

    log.info("Connecté au broker MQTT")
    announce(client)
    # Home Assistant redémarré : il faut lui réannoncer les capteurs.
    client.subscribe("homeassistant/status")


def on_message(client, userdata, message):
    if message.topic == "homeassistant/status" and message.payload == b"online":
        announce(client)


# ============================================================================
# Programme
# ============================================================================

running = True


def stop(*_):
    global running
    running = False


def main():
    logging.basicConfig(level=logging.INFO, stream=sys.stdout,
                        format="%(levelname)s %(message)s")

    with open(CREDENTIALS, encoding="utf-8") as fp:
        credentials = json.load(fp)

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                         client_id="raspberry_htu21d")
    client.username_pw_set(credentials["user"], credentials["passw"])
    client.will_set(STATUS_TOPIC, "offline", retain=True)
    client.on_connect = on_connect
    client.on_message = on_message
    client.connect_async(BROKER, PORT, 60)
    client.loop_start()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    temperature_channel = Channel(TEMPERATURE_TOPIC, TEMPERATURE_THRESHOLD,
                                  TEMPERATURE_MIN_INTERVAL_S)
    humidity_channel = Channel(HUMIDITY_TOPIC, HUMIDITY_THRESHOLD,
                               HUMIDITY_MIN_INTERVAL_S)

    with smbus2.SMBus(I2C_BUS) as bus:
        while running:
            try:
                temperature = read_temperature(bus)
                humidity = read_humidity(bus)
            except (OSError, SensorError) as error:
                log.warning("Lecture du HTU21D impossible : %s", error)
            else:
                now = time.monotonic()
                temperature_channel.update(client, temperature, now)
                humidity_channel.update(client, humidity, now)

            # Attente découpée pour s'arrêter vite sur SIGTERM.
            deadline = time.monotonic() + MEASURE_INTERVAL_S
            while running and time.monotonic() < deadline:
                time.sleep(0.5)

    try:
        client.publish(STATUS_TOPIC, "offline", retain=True).wait_for_publish(2)
    except (RuntimeError, ValueError):
        pass  # pas connecté : le message de testament s'en chargera
    client.loop_stop()
    client.disconnect()
    log.info("Arrêt")
    return 0


if __name__ == "__main__":
    sys.exit(main())
