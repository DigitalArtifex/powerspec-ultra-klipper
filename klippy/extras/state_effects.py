# Print-state and heat-up indicators for a Klipper PCA9632 chamber light.
from functools import partial
from pathlib import Path
from .pwm_cycle_time import MCU_pwm_cycle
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
        self.durations = {}
        self.sounds = {}
        self.sound_dir = Path(config.get('sound_dir', '~/printer_data/config/sounds')).expanduser()
        pin = config.get('speaker_pin', None)
        self.speaker = None
        if pin:
            pins = self.printer.lookup_object('pins')
            self.speaker = MCU_pwm_cycle(pins.lookup_pin(pin, can_invert=True),
                                         1. / 440., 0., 0.)
        self.notes = iter(())
        self.sounding = False
        self.next_change = 0.
        self.period = 1. / 440.
        self.audio_timer = self.reactor.register_timer(self.audio_tick)
        gcode.register_command('TEST_SOUND', self.test_sound)
        gcode.register_command('STOP_SOUND', self.stop_sound)
        legacy_color = config.get('color', 'C227F5')
        legacy_duration = config.getfloat('duration', 1., minval=.2)
        for state, default in defaults.items():
            key = state + '_color'
            color = config.get(key, legacy_color if state == 'heating' else default)
            if not re.fullmatch(r'[0-9a-fA-F]{6}', color):
                raise config.error('%s must be six hexadecimal digits' % key)
            self.colors[state] = tuple(int(color[i:i+2], 16) / 255.
                                       for i in (0, 2, 4))
            self.durations[state] = config.getfloat(state + '_duration', legacy_duration, minval=.2)
            filename = config.get(state + '_sound', None)
            if filename:
                if self.speaker is None:
                    raise config.error('Set speaker_pin to enable state sounds')
                try:
                    self.sounds[state] = self.read_sound(filename)
                except (ValueError, OSError) as exc:
                    raise config.error(str(exc))
            self.cycles[state] = config.getint(state + '_cycles', None, minval=1)
            gcode.register_command('LIGHT_' + state.upper(),
                                   partial(self.command, state))
        gcode.register_command('LIGHT_STOP', self.command_stop)
        self.observed = None

        self.ready_delta = config.getfloat('heating_ready_delta', config.getfloat('ready_delta', 1.), minval=0.)
        self.start_delta = config.getfloat('heating_start_delta', config.getfloat('start_delta', 3.),
                                           above=self.ready_delta)
        self.warming = set()
        self.started = None
        self.timer = self.reactor.register_timer(self.tick)
        self.printer.register_event_handler('klippy:ready', self.ready)
        self.printer.register_event_handler('klippy:shutdown', self.stop)
        self.printer.register_event_handler('klippy:disconnect', self.stop)

    def read_sound(self, name):
        if not re.fullmatch(r'[A-Za-z0-9_-]+\.tone', name):
            raise ValueError('Use a .tone filename inside sound_dir')
        notes = []
        with (self.sound_dir / name).open(encoding='utf-8-sig') as stream:
            for number, line in enumerate(stream, 1):
                for token in line.partition('#')[0].split():
                    if not re.fullmatch(r'(?:0[xX])?[0-9a-fA-F]{4}', token):
                        raise ValueError('%s line %d: expected NNDD, got %r'
                                         % (name, number, token))
                    word = int(token, 16)
                    note, ticks = divmod(word, 256)
                    if (note and not 24 <= note <= 96) or not ticks:
                        raise ValueError('%s line %d: invalid note or duration in %s'
                                         % (name, number, token))
                    notes.append((note, ticks))
                    if len(notes) > 4096:
                        raise ValueError('%s: maximum 4096 notes' % name)
        if not notes:
            raise ValueError('%s: empty melody' % name)
        return notes

    def play(self, notes):
        if self.speaker is None:
            return
        self.notes = iter(notes)
        self.reactor.update_timer(self.audio_timer, self.reactor.NOW)

    def test_sound(self, gcmd):
        if self.speaker is None:
            raise gcmd.error('Configure speaker_pin in [state_effects]')
        try:
            notes = self.read_sound(gcmd.get('FILE'))
        except (ValueError, OSError) as exc:
            raise gcmd.error(str(exc))
        self.play(notes)

    def stop_sound(self, gcmd):
        self.play(())

    def audio_tick(self, now):
        # A variable-frequency soft PWM change requires an empty MCU move queue.
        mcu = self.speaker.get_mcu()
        clock = mcu.estimated_print_time(now)
        if clock < self.next_change:
            return now + self.next_change - clock
        note, ticks = next(self.notes, (0, 0))
        if note:
            self.period = 1. / (440. * 2. ** ((note - 69) / 12.))
        if note or self.sounding:
            when = clock + .050
            self.speaker.set_pwm_cycle(when, .5 if note else 0., self.period)
            self.next_change = when + .010
        self.sounding = bool(note)
        return now + ticks * .1 if ticks else self.reactor.NEVER

    def ready(self):
        if self.speaker is not None:
            mcu = self.speaker.get_mcu()
            self.next_change = mcu.estimated_print_time(self.reactor.monotonic()) + .25
        self.print_stats = self.printer.lookup_object("print_stats", None)
        names = self.heaters.get_status(self.reactor.monotonic())['available_heaters']
        self.sensors = [(name, self.heaters.lookup_heater(name)) for name in names
                        if name == 'heater_bed' or re.fullmatch(r'extruder[0-9]*', name)]
        self.reactor.update_timer(self.timer, self.reactor.NOW)

    def stop(self, *args):
        self.reactor.update_timer(self.audio_timer, self.reactor.NEVER)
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
        self.play(self.sounds.get(state, ()))
        self.duration = self.durations[state]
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
        self.play(())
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
