# FlashForge Inventor v0.4 LCD ID probe. Distributed under GNU GPLv3.
class PowerSpecLCD:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.mcu = self.printer.lookup_object('mcu')
        pins = self.printer.lookup_object('pins')
        for pin in ('PD14 PD15 PD0 PD1 PE7 PE8 PE9 PE10 PE11 PE12 PE13 '
                    'PE14 PE15 PD8 PD9 PD10 PD4 PD5 PD11 PD7 PD13').split():
            pins.lookup_pin(pin)
        self.mcu.register_config_callback(self.build_config)
        self.printer.lookup_object('gcode').register_command(
            'POWERSPEC_READ_LCD_ID', self.read_id,
            desc='Read the stock Inventor LCD controller ID')

        self.printer.lookup_object('gcode').register_command(
            'LCD_TEST_BARS', self.test_bars, desc='Draw ILI9488 RGB test bars')

    def build_config(self):
        self.query = self.mcu.lookup_query_command(
            'powerspec_lcd_read_id', 'powerspec_lcd_id da=%hu db=%hu dc=%hu')

    def check_idle(self, gcmd):
        now = self.printer.get_reactor().monotonic()
        idle = self.printer.lookup_object('idle_timeout')
        sd = self.printer.lookup_object('virtual_sdcard', None)
        if idle.get_status(now)['state'] == 'Printing' or (sd and sd.is_active()):
            raise gcmd.error('Run LCD diagnostics while the printer is idle')

    def read_id(self, gcmd):
        self.check_idle(gcmd)
        result = self.query.send()
        words = tuple(result[key] for key in ('da', 'db', 'dc'))
        model = {(0x54, 0x80, 0x66): 'ILI9488',
                 (0x40, 0x00, 0x00): 'OTM4802'}.get(words, 'unrecognized')
        gcmd.respond_info('LCD DA=%04X DB=%04X DC=%04X (%s)' % (words + (model,)))


    def test_bars(self, gcmd):
        self.check_idle(gcmd)
        self.printer.send_event("powerspec:diagnostic")
        self.initialize_panel(gcmd, bars=True)
        gcmd.respond_info("LCD test sent: red, green, blue; white upper-left marker")

    def initialize_panel(self, gcmd, bars=False):
        # The ID read also configures the FSMC pins and bus timing.
        result = self.query.send()
        if tuple(result[k] for k in ('da', 'db', 'dc')) != (0x54, 0x80, 0x66):
            raise self.printer.command_error('ILI9488 ID check failed')
        draw = self.mcu.lookup_query_command(
            'powerspec_lcd_factory_bars stage=%hu', 'powerspec_lcd_bars_ack stage=%hu')
        reactor = self.printer.get_reactor()
        stages = (0, 324, 1, 2, 325)
        if bars:
            stages += tuple(range(3, 323))
        for stage in stages:
            try:
                ack = draw.send([stage])
            except Exception as exc:
                raise self.printer.command_error(
                    "LCD initialization stage %d failed: %s" % (stage, exc)) from exc
            if ack['stage'] != stage:
                raise self.printer.command_error('LCD test acknowledgement mismatch')
            if stage in (0, 324, 1, 2):
                reactor.pause(reactor.monotonic() + 0.150)



def load_config(config):
    return PowerSpecLCD(config)
