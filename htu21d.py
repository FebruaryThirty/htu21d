#!/usr/bin/env python3

import json
import time
import smbus2


# ============================================================
# CONFIGURATION
# ============================================================

I2C_BUS = 1
HTU21D_ADDR = 0x40

# Identifiant du Raspberry parent
RASPBERRY_DEVICE_ID = "raspberry_gateway"


# ============================================================
# I2C / HTU21D
# ============================================================

bus = smbus2.SMBus(I2C_BUS)


def _read_sensor(command):
    """
    Lit 3 octets depuis le HTU21D.
    """

    msg = smbus2.i2c_msg.write(
        HTU21D_ADDR,
        [command]
    )

    bus.i2c_rdwr(msg)

    time.sleep(0.1)

    read = smbus2.i2c_msg.read(
        HTU21D_ADDR,
        3
    )

    bus.i2c_rdwr(read)

    data = list(read)

    raw = (data[0] << 8) | data[1]

    # Les 2 bits de statut ne font pas partie de la mesure
    raw &= 0xFFFC

    return raw


def read_temperature():
    raw = _read_sensor(0xE3)

    temperature = -46.85 + (175.72 * raw / 65536.0)

    return temperature


def read_humidity():
    raw = _read_sensor(0xE5)

    humidity = -6.0 + (125.0 * raw / 65536.0)

    humidity = max(0.0, min(100.0, humidity))

    return humidity


# ============================================================
# BOUCLE PRINCIPALE
# ============================================================

if __name__ == '__main__':
    try:
        temperature = read_temperature()
        humidity = read_humidity()

        print(
            f" 🌡 Température : {temperature:.2f} °C"
        )

        print(
            f" 💧 Humidité   : {humidity:.2f} %"
        )
    except Exception as e:

        print("Erreur HTU21D :", e)
