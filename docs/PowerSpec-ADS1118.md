# PowerSpec dual thermocouple support

Firmware baseline: [Klipper v0.14.0](https://github.com/Klipper3d/klipper/tree/c9559fa04ec6b11fb1a9a1610903546319fcf310).
ADS1118 source: [Jacob Dockter's Klipper fork](https://github.com/dockterj/klipper/tree/5358673d5eefd7850926c35e8b3be53d8f66aa33).

The Inventor ControlBoard v0.4 connects the converter to SPI1 (PA5/PA6/PA7), with chip select on PA4. Configure one shared converter before the two tool sensors:

```ini
[ads1118]
sensor_pin: PA4
spi_bus: spi1
spi_speed: 1000000
```

Each extruder uses `sensor_type: ads1118_typek`. Assign `sensor_pin: ads1118:pin_0` or `ads1118:pin_1` according to the physical wiring. Build host and MCU firmware from the same source revision with ADS1118 support enabled. Check channel pairing by externally warming each nozzle with heater power disconnected.
