# PowerSpec stock display. Rendering and printer requests run in Klippy.
import io
import logging
import os
import re
from collections import deque

from .powerspec_lcd import PowerSpecLCD
from .powerspec_touch import PowerSpecTouch, project

SIZE = (480, 320)
# Palette entries are shared across the status and heater pages.
COLORS = [(16, 22, 31), (240, 244, 248), (168, 185, 201), (37, 49, 63),
          (97, 216, 190), (177, 52, 52), (255, 190, 110)]


def tiles(image):
    # Pillow packs the host-rendered palette indices in native code.
    raw = image.tobytes('raw', 'P;4')
    for band in range(0, len(raw), 8 * 240):
        rows = [raw[n:n+240] for n in range(band, band+8*240, 240)]
        for x in range(0, 240, 4):
            yield b''.join(row[x:x+4] for row in rows)


SOLID_TILES = {bytes([n * 17]) * 32: n for n in range(16)}


def paint_runs(image, sent):
    start, count, last = 0, 0, None
    for i, data in enumerate(tiles(image)):
        dirty = sent.get(i) != data
        if count and dirty and data == last and count < 8 and i % 60:
            count += 1
            continue
        if count:
            yield start, count, last
            count = 0
        if dirty:
            if data in SOLID_TILES:
                start, count, last = i, 1, data
            else:
                yield i, 1, data
    if count:
        yield start, count, last



class ILI9488:
    def __init__(self, config):
        try:
            from PIL import Image, ImageDraw, ImageFont
        except ImportError:
            raise config.error("ILI9488 display requires Pillow in klippy-env")
        self.Image, self.Draw = Image, ImageDraw.Draw
        self.printer = config.get_printer()
        self.reactor = self.printer.get_reactor()
        self.gcode = self.printer.lookup_object('gcode')
        if config.get_name() == 'ili9488':
            for section in ('powerspec_display', 'powerspec_lcd', 'powerspec_touch',
                            'output_pin lcd_backlight', 'static_digital_output touchscreen_cs'):
                if config.has_section(section):
                    raise config.error("Move [%s] settings into [ili9488] first" % section)
            self.lcd = PowerSpecLCD(config)
            self.touch = PowerSpecTouch(config, lcd=self.lcd)
            self.configure_backlight(config)
        else:
            self.configure_legacy(config)
        if not config.has_section('gcode_macro IDENTIFY_SCREEN'):
            self.gcode.register_command('IDENTIFY_SCREEN', self.lcd.read_id)
        self.mcu = self.printer.lookup_object('mcu')
        self.font = {}
        try:
            for size in (16, 20, 28):
                self.font[size] = ImageFont.truetype('DejaVuSans.ttf', size)
        except OSError:
            raise config.error("ILI9488 display requires fonts-dejavu-core")
        self.logo = None
        path = config.get('boot_logo', None)
        self.auto_start = config.getboolean('auto_start', True)
        self.started = self.starting = False
        self.logo_time = config.getfloat('boot_logo_seconds', 2., minval=0.)
        if path:
            folder = os.path.dirname(self.printer.get_start_args()['config_file'])
            path = os.path.join(folder, os.path.expanduser(path))
            try:
                if path.lower().endswith('.svg'):
                    import cairosvg
                    path = io.BytesIO(cairosvg.svg2png(url=path))
                elif not path.lower().endswith('.bmp'):
                    raise ValueError("expected .bmp or .svg")
                with Image.open(path) as src:
                    src = src.convert('RGBA')
                    src.thumbnail(SIZE, Image.Resampling.LANCZOS)
                    frame = Image.new('RGB', SIZE, COLORS[0])
                    frame.paste(src, ((480-src.width)//2, (320-src.height)//2), src)
                    self.logo = frame.quantize(colors=16)
            except Exception as exc:
                raise config.error("Unable to load boot_logo: %s" % exc)
        self.ui_palette = [v for color in COLORS for v in color]
        self.virtual = None
        if config.getchoice('frontend', {'native': False, 'klipperscreen': True}, 'native'):
            from .powerspec_virtual import VirtualPanel
            from .powerspec_wire import PALETTE
            self.virtual = VirtualPanel(self)
            self.ui_palette = PALETTE
            for event in ('klippy:disconnect', 'klippy:shutdown'):
                self.printer.register_event_handler(event, self.virtual.close)
        self.pending = deque()
        self.sent = {}
        self.page = 0
        self.homing = False
        self.suspended = False
        self.armed = False
        self.controls = None
        self.logo_until = None
        self.next_frame = 0.
        self.last_model = None
        self.printer.register_event_handler('klippy:ready', self.ready)
        self.printer.register_event_handler('homing:home_rails_begin', self.home_begin)
        self.printer.register_event_handler('homing:home_rails_end', self.home_end)
        self.printer.register_event_handler('gcode:command_error', self.home_end)
        self.printer.register_event_handler('powerspec:diagnostic', self.suspend)
        self.gcode.register_command('LCD_SHOW_STATUS', self.resume)

    def configure_backlight(self, config):
        from .output_pin import GCodeRequestQueue
        pins = self.printer.lookup_object('pins')
        self.backlight = pins.setup_pin('digital_out', config.get('backlight_pin', 'PG11'))
        self.backlight.setup_max_duration(0.)
        self.backlight.setup_start_value(
            config.getint('backlight_value', 1, minval=0, maxval=1),
            config.getint('backlight_shutdown_value', 0, minval=0, maxval=1))
        self.backlight_queue = GCodeRequestQueue(
            config, self.backlight.get_mcu(), self.backlight.set_digital)
        self.gcode.register_mux_command('SET_PIN', 'PIN', 'lcd_backlight',
                                        self.set_backlight)

    def set_backlight(self, gcmd):
        value = gcmd.get_float('VALUE')
        if value not in (0., 1.):
            raise gcmd.error("LCD backlight VALUE must be 0 or 1")
        self.backlight_queue.queue_gcode_request(value)

    def configure_legacy(self, config):
        if config.has_section('powerspec_lcd'):
            self.lcd = self.printer.load_object(config, 'powerspec_lcd')
        else:
            self.lcd = PowerSpecLCD(config)
        if config.has_section('powerspec_touch'):
            self.touch = self.printer.load_object(config, 'powerspec_touch')
            self.touch.lcd = self.lcd
        else:
            self.touch = PowerSpecTouch(config, lcd=self.lcd)
        if not config.has_section('output_pin lcd_backlight'):
            pins = self.printer.lookup_object('pins')
            backlight = pins.setup_pin('digital_out', 'PG11')
            backlight.setup_max_duration(0.)
            backlight.setup_start_value(1, 0)

    def home_begin(self, *args):
        self.homing = True
        self.next_frame = 0.

    def home_end(self, *args):
        self.homing = False
        self.next_frame = 0.

    def suspend(self):
        if self.virtual:
            self.virtual.close()
        self.suspended = True
        self.controls = None
        self.pending.clear()

    def resume(self, gcmd):
        if self.touch.mode:
            raise gcmd.error("Finish the touch diagnostic first")
        if self.starting:
            raise gcmd.error("LCD initialization already in progress")
        if not self.started:
            self.lcd.check_idle(gcmd)
            self.boot(self.reactor.monotonic())
            return
        self.suspended = False
        self.sent.clear()
        self.last_model = self.controls = None
        self.next_frame = 0.
        self.logo_until = 0.
        self.armed = False
        self.set_palette(self.ui_palette)

    def ready(self):
        self.tool = self.printer.lookup_object('toolhead')
        self.print_stats = self.printer.lookup_object('print_stats', None)
        self.pause = self.printer.lookup_object('pause_resume', None)
        self.sd = self.printer.lookup_object('virtual_sdcard', None)
        settings = self.printer.lookup_object('configfile').get_status(0.)['settings']
        names = sorted((n for n in settings if re.fullmatch(r'extruder\d*', n)),
                       key=lambda n: int(n[8:] or 0))
        self.heaters = [(n, self.printer.lookup_object(n).get_heater()) for n in names]
        bed = self.printer.lookup_object('heater_bed', None)
        if bed is not None:
            self.heaters.append(('Bed', bed))
        self.next_touch = 0.
        self.fill = self.mcu.try_lookup_command(
            'powerspec_fill x=%c y=%c count=%c color=%c')
        self.send_tile = self.mcu.lookup_command('powerspec_tile x=%c y=%c data=%*s')
        self.send_color = self.mcu.lookup_command('powerspec_palette index=%c color=%hu')
        if self.auto_start:
            self.reactor.register_callback(self.boot)

    def boot(self, eventtime):
        if self.started or self.starting or self.printer.is_shutdown():
            return
        self.starting = True
        try:
            self.lcd.initialize_panel(None)
        except Exception as exc:
            logging.exception("PowerSpec LCD initialization stopped")
            self.gcode.respond_info("LCD initialization stopped: %s" % exc)
            return
        finally:
            self.starting = False
        self.started = True
        self.suspended = False
        if self.logo is not None:
            self.set_palette(self.logo.getpalette())
            self.enqueue(self.logo)
        else:
            self.logo_until = 0.
            self.set_palette(self.ui_palette)
        self.reactor.register_timer(self.tick, self.reactor.NOW)

    def set_palette(self, palette):
        for i in range(0, min(48, len(palette)), 3):
            r, g, b = palette[i:i+3]
            self.send_color.send([i//3, (r >> 3) << 11 | (g >> 2) << 5 | (b >> 3)])

    def enqueue(self, image):
        self.pending = deque(paint_runs(image, self.sent))

    def state(self, now):
        job = self.print_stats.get_status(now) if self.print_stats else {}
        paused = self.pause and self.pause.get_status(now)['is_paused']
        state = job.get('state', 'standby')
        busy = state == 'printing'
        if self.sd and self.sd.is_active():
            busy = True
        if self.homing:
            label = 'Homing'
        elif paused or state == 'paused':
            label = 'Paused'
        elif busy:
            label = 'Printing'
        else:
            label = 'Ready' if state == 'standby' else state.capitalize()
        return label, job.get('filename', '')

    def model(self, now):
        state, filename = self.state(now)
        active = self.tool.get_status(now)['extruder']
        rows = []
        for name, heater in self.heaters:
            h = heater.get_status(now)
            rows.append((name, round(h['temperature']), round(h['target']), name == active))
        return state, filename, tuple(rows), self.page

    def render(self, model):
        state, filename, rows, page = model
        im = self.Image.new('P', SIZE, 0)
        draw = self.Draw(im)
        def label(x, y, text, size=20, color=1):
            draw.text((x, y), text, font=self.font[size], fill=color)
        label(12, 4, state, 28)
        pages = max(1, (len(rows)+3)//4)
        if pages > 1:
            label(340, 10, 'Page %d/%d  >' % (page+1, pages), 16, 4)
        label(12, 47, filename[:44], 16, 2)
        for i, (name, actual, target, active) in enumerate(rows[page*4:page*4+4]):
            y = 76 + 44*i
            draw.rectangle((8, y, 471, y+39), fill=3)
            label(16, y+5, name.capitalize(), color=4 if active else 1)
            label(285, y+5, '%d / %d °C' % (actual, target))
        action = None
        if self.pause and state in ('Printing', 'Paused'):
            action = 'RESUME' if state == 'Paused' else 'PAUSE'
            draw.rectangle((8, 260, 227, 311), fill=3)
            label(22, 272, action.title())
        stop = state in ('Printing', 'Homing')
        draw.rectangle((236, 260, 471, 311), fill=5 if stop else 3)
        label(247, 272, 'Emergency stop', color=1 if stop else 2)
        self.desired_controls = (pages, action)
        self.enqueue(im)

    def tap(self, now):
        if self.touch.mode or not self.touch.matrix:
            self.armed = False
            return
        sample = self.touch.sample()
        if sample is None:
            self.armed = True
            return
        if not self.armed:
            return
        self.armed = False
        x, y = project(self.touch.matrix, sample[:2])
        if self.controls is None:
            return
        pages, action = self.controls
        state, _ = self.state(now)
        if state in ('Printing', 'Homing') and 236 <= x <= 471 and 260 <= y <= 311:
            self.printer.invoke_shutdown("Emergency stop from PowerSpec touchscreen")
        elif pages > 1 and 340 <= x < 480 and 0 <= y < 44:
            self.page = (self.page+1) % pages
            self.next_frame = 0.
        elif 8 <= x <= 227 and 260 <= y <= 311:
            expected = {'Paused': 'RESUME', 'Printing': 'PAUSE'}.get(state)
            if action and action == expected:
                self.reactor.register_callback(lambda t: self.request(action, t))

    def request(self, action, now):
        state, _ = self.state(now)
        if (state, action) in (('Paused', 'RESUME'), ('Printing', 'PAUSE')):
            try:
                self.gcode.run_script(action)
            except self.printer.command_error as exc:
                self.gcode.respond_info(str(exc))

    def tick(self, now):
        if self.printer.is_shutdown():
            return self.reactor.NEVER
        if self.suspended:
            return now + .1
        try:
            if self.logo_until is None and not self.pending:
                self.logo_until = now + self.logo_time
            if self.logo_until is not None and self.logo_until > 0 and now >= self.logo_until:
                self.logo_until = 0.
                self.sent.clear()
                self.set_palette(self.ui_palette)
            if self.logo_until == 0. and self.virtual:
                self.virtual.update(now)
            elif self.logo_until == 0. and now >= self.next_frame:
                model = self.model(now)
                if model != self.last_model:
                    self.render(model)
                    self.last_model = model
                self.next_frame = now + .5
            if not self.virtual and self.logo_until == 0. and not self.touch.mode and now >= self.next_touch:
                self.next_touch = now + .05
                self.tap(now)
            # Bound both USB traffic and LCD work per dispatch.
            commands = written = 0
            while self.pending and commands < 24 and written < 64:
                i, count, data = self.pending.popleft()
                if self.fill is not None and data in SOLID_TILES:
                    self.fill.send([i % 60, i // 60, count, SOLID_TILES[data]])
                    commands += 1
                else:
                    for tile in range(i, i + count):
                        self.send_tile.send([tile % 60, tile // 60, data])
                    commands += count
                for tile in range(i, i + count):
                    self.sent[tile] = data
                written += count
            if not self.virtual and not self.pending and self.last_model is not None:
                self.controls = self.desired_controls
        except Exception:
            logging.exception("PowerSpec display update failed")
            self.gcode.respond_info("PowerSpec display stopped; see klippy.log")
            return self.reactor.NEVER
        return self.reactor.monotonic() + (.012 if self.pending else .050)


def load_config(config):
    return ILI9488(config)
