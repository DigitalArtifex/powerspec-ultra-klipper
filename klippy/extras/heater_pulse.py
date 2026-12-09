# Automatic heat-up indicator for a Klipper PCA9632 chamber light.
import math
import re


class HeaterPulse:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.reactor = self.printer.get_reactor()
        self.light = self.printer.load_object(
            config, 'pca9632 ' + config.get('light', 'chamber_light'))
        self.heaters = self.printer.load_object(config, 'heaters')
        color = config.get('color', 'C227F5')
        if not re.fullmatch(r'[0-9a-fA-F]{6}', color):
            raise config.error('color must be six hexadecimal digits')
        self.rgb = tuple(int(color[i:i+2], 16) / 255. for i in (0, 2, 4))
        self.duration = config.getfloat('duration', 1., minval=.2)
        self.ready_delta = config.getfloat('ready_delta', 1., minval=0.)
        self.start_delta = config.getfloat('start_delta', 3.,
                                           above=self.ready_delta)
        self.warming = set()
        self.started = None
        self.timer = self.reactor.register_timer(self.tick)
        self.printer.register_event_handler('klippy:ready', self.ready)
        self.printer.register_event_handler('klippy:shutdown', self.stop)
        self.printer.register_event_handler('klippy:disconnect', self.stop)

    def ready(self):
        names = self.heaters.get_status(self.reactor.monotonic())['available_heaters']
        self.sensors = [(name, self.heaters.lookup_heater(name)) for name in names
                        if name == 'heater_bed' or re.fullmatch(r'extruder[0-9]*', name)]
        self.reactor.update_timer(self.timer, self.reactor.NOW)

    def stop(self, *args):
        self.reactor.update_timer(self.timer, self.reactor.NEVER)

    def tick(self, now):
        for name, sensor in self.sensors:
            temp, target = sensor.get_temp(now)
            gap = target - temp
            if target <= 0 or gap <= self.ready_delta:
                self.warming.discard(name)
            elif gap >= self.start_delta:
                self.warming.add(name)
        if self.warming:
            if self.started is None:
                self.started = now
            phase = ((now - self.started) % self.duration) / self.duration
            level = .5 - .5 * math.cos(2 * math.pi * phase)
            color = tuple(value * level for value in self.rgb) + (0.,)
            self.light.update_leds([color], None)
            return now + min(.05, self.duration / 8.)
        if self.started is not None:
            self.started = None
            # Preserve the underlying Klipper color, including changes during warmup.
            self.light.update_leds(self.light.get_status(now)['color_data'], None)
        return now + .5


def load_config(config):
    return HeaterPulse(config)
