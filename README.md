# htu21d

Capteur de température et d'humidité **HTU21D** branché en I2C sur un Raspberry Pi,
publié dans **Home Assistant** par MQTT (avec l'annonce automatique *discovery*).

## Fichiers

- `htu21d_mqtt.py` : le service. Mesure toutes les 2 s, lisse sur 3 mesures et publie
  dès qu'une valeur bouge (au moins une fois par minute pour que Home Assistant voie le capteur vivant).
- `htu21d.py` : lecture simple du capteur, utile pour tester le câblage.

## Installation

```sh
sudo apt install python3-smbus2 python3-paho-mqtt   # ou pip install smbus2 paho-mqtt
```

Activer l'I2C (`raspi-config` → *Interface Options* → *I2C*). Le capteur répond à l'adresse `0x40`
sur le bus 1.

Identifiants MQTT dans `~/.cred/cred_htu21d.json` :

```json
{"user": "...", "passw": "..."}
```

L'adresse du broker (`BROKER`) se règle en haut de `htu21d_mqtt.py`.

## Service systemd

`/etc/systemd/system/mqtt-htu21d.service` :

```ini
[Unit]
Description=Pont MQTT pour sensor htu21d
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=picsel
WorkingDirectory=/home/picsel/Programmation/Domotique/htu21d
ExecStart=/usr/bin/python3 /home/picsel/Programmation/Domotique/htu21d/htu21d_mqtt.py
Environment=PYTHONUNBUFFERED=1
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

```sh
sudo systemctl enable --now mqtt-htu21d
```

## Licence

GPLv3, voir [LICENSE](LICENSE).
