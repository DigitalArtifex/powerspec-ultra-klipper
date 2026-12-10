# Print-state and heat-up indicators for a Klipper PCA9632 chamber light.
from functools import partial
import math
import re


class StateEffects:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.reactor = self.printer.get_reactor()
        self.light = self.printer.load_object(
            config, 'pca9632 ' + config.get('light', 'chamber_light'))
        self.heaters = self.printer.load_object(config, 'heaters')
        defaults = dict(standby='8090A0', printing='3090FF', paused='FFB000',
                        cancelled='FF4000', complete='00C060', error='FF0000',
                        heating='C227F5')
        self.colors = {}
        self.cycles = {}
        gcode = self.printer.lookup_object('gcode')
        for state, default in defaults.items():
            key = 'color' if state == 'heating' else state + '_color'
            color = config.get(key, default)
            if not re.fullmatch(r'[0-9a-fA-F]{6}', color):
                raise config.error('%s must be six hexadecimal digits' % key)
            self.colors[state] = tuple(int(color[i:i+2], 16) / 255.
                                       for i in (0, 2, 4))
            self.cycles[state] = config.getint(state + '_cycles', None, minval=1)
            gcode.register_command('LIGHT_' + state.upper(),
                                   partial(self.command, state))
        gcode.register_command('LIGHT_STOP', self.command_stop)
        self.observed = None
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
        self.print_stats = self.printer.lookup_object("print_stats", None)
        names = self.heaters.get_status(self.reactor.monotonic())['available_heaters']
        self.sensors = [(name, self.heaters.lookup_heater(name)) for name in names
                        if name == 'heater_bed' or re.fullmatch(r'extruder[0-9]*', name)]
        self.reactor.update_timer(self.timer, self.reactor.NOW)

    def stop(self, *args):
        self.reactor.update_timer(self.timer, self.reactor.NEVER)

    def current_state(self, now):
        for name, sensor in self.sensors:
            temp, target = sensor.get_temp(now)
            gap = target - temp
            if target <= 0 or gap <= self.ready_delta:
                self.warming.discard(name)
            elif gap >= self.start_delta:
                self.warming.add(name)
        state = self.print_stats.get_status(now)['state'] if self.print_stats else 'standby'
        if state in ('paused', 'cancelled', 'error'):
            return state
        if self.warming:
            return 'heating'
        return state if state in self.colors else 'standby'

    def begin(self, state, cycles, now):
        self.effect = state
        self.limit = cycles
        self.started = now

    def restore(self, now):
        self.started = None
        self.light.update_leds(self.light.get_status(now)['color_data'], None)

    def command(self, state, gcmd):
        cycles = gcmd.get_int('CYCLES', None, minval=1)
        now = self.reactor.monotonic()
        self.observed = self.current_state(now)
        self.begin(state, cycles, now)
        self.reactor.update_timer(self.timer, self.reactor.NOW)

    def command_stop(self, gcmd):
        now = self.reactor.monotonic()
        self.observed = self.current_state(now)
        self.restore(now)

    def tick(self, now):
        state = self.current_state(now)
        if state != self.observed:
            self.observed = state
            self.begin(state, self.cycles[state], now)
        if self.started is not None and self.limit is not None:
            if now - self.started >= self.duration * self.limit:
                self.restore(now)
        if self.started is not None:
            phase = ((now - self.started) % self.duration) / self.duration
            level = .5 - .5 * math.cos(2 * math.pi * phase)
            color = tuple(value * level for value in self.colors[self.effect]) + (0.,)
            self.light.update_leds([color], None)
            return now + min(.05, self.duration / 8.)
        return now + .5


def load_config(config):
    return StateEffects(config)
