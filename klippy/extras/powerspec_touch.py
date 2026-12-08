# Touch diagnostics for the Inventor XPT2046 and landscape 480x320 LCD.
import logging
from statistics import median

from . import bus

TARGETS = ((40, 40), (439, 40), (40, 279), (439, 279))


def fit(points):
    (x0, y0), (x1, y1), (x2, y2) = points
    dx1, dy1 = x1 - x0, y1 - y0
    dx2, dy2 = x2 - x0, y2 - y0
    det = dx1 * dy2 - dx2 * dy1
    if abs(det) < 10000:
        raise ValueError("Calibration taps cover too little area")
    a, b = 399 * dy2 / det, -399 * dx2 / det
    d, e = -239 * dy1 / det, 239 * dx1 / det
    return (a, b, 40 - a*x0 - b*y0, d, e, 40 - d*x0 - e*y0)


def project(matrix, point):
    a, b, c, d, e, f = matrix
    x, y = point
    return round(a*x + b*y + c), round(d*x + e*y + f)


class PowerSpecTouch:
    def __init__(self, config, lcd=None):
        self.printer = config.get_printer()
        self.gcode = self.printer.lookup_object('gcode')
        self.reactor = self.printer.get_reactor()
        self.lcd = lcd
        prefix = "touch_" if config.get_name() == "ili9488" else ""
        self.calibration_option = prefix + "calibration"
        if lcd is None:
            self.spi = bus.MCU_SPI_from_config(config, 0, default_speed=500000)
        else:
            pins = self.printer.lookup_object('pins')
            cs = pins.lookup_pin(config.get(prefix + 'cs_pin', 'PG9'))
            spi_bus = config.get(prefix + 'spi_bus', 'spi1_PA6_PA7_PA5')
            speed = config.getint(prefix + 'spi_speed', 500000, minval=100000)
            self.spi = bus.MCU_SPI(cs['chip'], spi_bus, cs['pin'], 0, speed)
        self.threshold = config.getint(prefix + 'pressure_min', 100, minval=1, maxval=4094)
        self.matrix = config.getfloatlist(self.calibration_option, None, count=6)
        self.name = config.get_name()
        self.mode = None
        self.timer = self.reactor.register_timer(self.poll)
        self.gcode.register_command('LCD_TEST_TOUCH', self.test)
        self.gcode.register_command('LCD_CALIBRATE_TOUCH', self.calibrate)
        self.gcode.register_command('LCD_TOUCH_STOP', self.stop)
        self.printer.register_event_handler('klippy:shutdown', self.shutdown)

    def shutdown(self):
        self.mode = None
        self.reactor.update_timer(self.timer, self.reactor.NEVER)

    def start(self, mode, seconds):
        self.mode = mode
        self.points = []
        self.samples = []
        self.released = 0
        self.armed = False
        self.last_report = 0.
        self.deadline = self.reactor.monotonic() + seconds
        self.reactor.update_timer(self.timer, self.reactor.NOW)

    def test(self, gcmd):
        if self.mode:
            raise gcmd.error("Touch session already active")
        lcd = self.lcd or self.printer.lookup_object('powerspec_lcd')
        lcd.check_idle(gcmd)
        seconds = gcmd.get_int('SECONDS', 30, minval=1, maxval=300)
        self.last_mark = None
        if self.matrix:
            self.mark = self.spi.get_mcu().lookup_command(
                'powerspec_lcd_mark x=%hu y=%hu')
            self.gcode.run_script_from_command('LCD_TEST_BARS')
        self.start('test', seconds)
        gcmd.respond_info("Touch test started. Release the panel, then tap or drag.")

    def calibrate(self, gcmd):
        if self.mode:
            raise gcmd.error("Touch session already active")
        self.target = self.spi.get_mcu().lookup_query_command(
            'powerspec_lcd_target index=%c visible=%c',
            'powerspec_target_done index=%c')
        self.gcode.run_script_from_command('LCD_TEST_BARS')
        self.start('calibrate', 120)
        self.show(0, True)
        gcmd.respond_info("Release, then tap and briefly hold each white cross.")

    def show(self, index, visible):
        self.target.send([index, int(visible)])

    def finish(self):
        mode, self.mode = self.mode, None
        if mode == 'calibrate' and len(self.points) < 4:
            self.show(len(self.points), False)

    def stop(self, gcmd):
        self.finish()
        gcmd.respond_info("Touch session stopped")

    def sample(self):
        # One short, chip-selected SPI transaction. Z1, X, Y, then Z1
        # again to discard coordinate conversions spanning a release.
        reply = self.spi.spi_transfer([0xb0, 0, 0, 0xd0, 0, 0,
                                       0x90, 0, 0, 0xb0, 0, 0])['response']
        z, x, y, end_z = [((reply[i] << 8 | reply[i+1]) >> 3) & 4095
                          for i in (1, 4, 7, 10)]
        if min(z, end_z) < self.threshold or max(z, end_z) == 4095:
            return None
        return (x, y, z)

    def accept(self, point):
        index = len(self.points)
        self.show(index, False)
        self.points.append(point)
        if index < 3:
            self.show(index + 1, True)
            return
        self.mode = None
        matrix = fit(self.points[:3])
        x, y = project(matrix, point)
        if max(abs(x - 439), abs(y - 279)) > 12:
            raise ValueError("Verification tap mapped to (%d,%d), expected (439,279)"
                             % (x, y))
        self.matrix = matrix
        values = ', '.join('%.10g' % value for value in matrix)
        self.printer.lookup_object('configfile').set(self.name, self.calibration_option, values)
        self.gcode.respond_info("Verified at (%d,%d). Run SAVE_CONFIG to persist."
                                % (x, y))

    def poll(self, eventtime):
        if not self.mode:
            return self.reactor.NEVER
        try:
            idle = self.printer.lookup_object('idle_timeout').get_status(eventtime)
            sd = self.printer.lookup_object('virtual_sdcard', None)
            if (eventtime >= self.deadline or idle['state'] == 'Printing'
                    or (sd and sd.is_active())):
                self.finish()
                self.gcode.respond_info("Touch session ended")
                return self.reactor.NEVER
            point = self.sample()
            if point is None:
                self.released += 1
                if self.released == 2:
                    if self.mode == 'test' and self.samples:
                        self.gcode.respond_info("Touch released")
                    elif self.mode == 'calibrate' and len(self.samples) >= 3:
                        xs, ys = zip(*self.samples)
                        if max(xs)-min(xs) <= 100 and max(ys)-min(ys) <= 100:
                            self.accept((median(xs), median(ys)))
                        else:
                            self.gcode.respond_info("Tap moved; repeat this target")
                    self.samples.clear()
                    self.armed = True
            elif self.armed:
                self.released = 0
                x, y, z = point
                if self.mode == 'test' and self.matrix:
                    px, py = project(self.matrix, (x, y))
                    mark = (max(0, min(479, px)), max(0, min(319, py)))
                    if mark != self.last_mark:
                        self.mark.send(mark)
                        self.last_mark = mark
                if self.mode == 'test' and (not self.samples or
                                            eventtime - self.last_report >= .25):
                    msg = "Touch raw X=%d Y=%d Z1=%d" % point
                    if self.matrix:
                        msg += " pixel X=%d Y=%d" % project(self.matrix, (x, y))
                    self.gcode.respond_info(msg)
                    self.last_report = eventtime
                self.samples.append((x, y))
                self.samples = self.samples[-7:]
            else:
                self.released = 0
        except Exception as exc:
            logging.exception("Touch diagnostic ended")
            self.mode = None
            self.gcode.respond_info("Touch diagnostic ended: %s" % exc)
        return self.reactor.monotonic() + .05 if self.mode else self.reactor.NEVER


def load_config(config):
    return PowerSpecTouch(config)
