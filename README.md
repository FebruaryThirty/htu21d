# htu21d

**HTU21D** temperature and humidity sensor wired over I2C to a Raspberry Pi, published to **Home Assistant** over
MQTT (with MQTT discovery).

> Code comments and log messages are in French.

## Files

- `htu21d_mqtt.py`: the service. Measures every 2 s, smooths over the last 3 readings and publishes as soon as a
  value changes (at least once a minute, so Home Assistant sees the sensor as alive).
- `htu21d.py`: simple sensor reading, handy to test the wiring.

## Installation

```sh
sudo apt install python3-smbus2 python3-paho-mqtt   # or: pip install smbus2 paho-mqtt
```

Enable I2C (`raspi-config` → *Interface Options* → *I2C*). The sensor answers at address `0x40` on bus 1.

MQTT credentials go in `~/.cred/cred_htu21d.json`:

```json
{"user": "...", "passw": "..."}
```

The broker address (`BROKER`) is set at the top of `htu21d_mqtt.py`.

## systemd service

`/etc/systemd/system/mqtt-htu21d.service`:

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

## License

GPLv3, see [LICENSE](LICENSE).
