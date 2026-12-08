// Identify the PowerSpec/FlashForge parallel LCD on Inventor ControlBoard v0.4.
// Distributed under the GNU GPLv3 license.
#include "board/gpio.h"
#include "command.h"
#include "internal.h"

static const uint8_t lcd_pins[] = {
    GPIO('D',14), GPIO('D',15), GPIO('D',0), GPIO('D',1),
    GPIO('E',7), GPIO('E',8), GPIO('E',9), GPIO('E',10),
    GPIO('E',11), GPIO('E',12), GPIO('E',13), GPIO('E',14),
    GPIO('E',15), GPIO('D',8), GPIO('D',9), GPIO('D',10),
    GPIO('D',4), GPIO('D',5), GPIO('D',11), GPIO('D',7)
};

static uint16_t
lcd_id_word(uint16_t reg)
{
    // NE1 bank, PD11 = FSMC_A16. The 16-bit bus shifts A16 by one.
    volatile uint16_t *cmd = (volatile uint16_t *)0x60000000;
    volatile uint16_t *data = (volatile uint16_t *)0x60020000;
    *cmd = reg;
    __DSB();
    (void)*data;  // First read after register selection is a dummy.
    return *data;
}

void
command_powerspec_lcd_read_id(uint32_t *args)
{
    RCC->AHB3ENR |= RCC_AHB3ENR_FSMCEN;
    (void)RCC->AHB3ENR;
    FSMC_Bank1->BTCR[0] = FSMC_BCR1_MWID_0 | FSMC_BCR1_WREN;
    // Slow asynchronous read/write timing from the FlashForge read cycle.
    FSMC_Bank1->BTCR[1] = 15 | (15 << 4) | (24 << 8);
    FSMC_Bank1->BTCR[0] |= FSMC_BCR1_MBKEN;
    for (unsigned int i = 0; i < sizeof(lcd_pins); i++)
        gpio_peripheral(lcd_pins[i], GPIO_FUNCTION(12) | GPIO_HIGH_SPEED, 0);
    uint16_t da = lcd_id_word(0xda);
    uint16_t db = lcd_id_word(0xdb);
    uint16_t dc = lcd_id_word(0xdc);
    sendf("powerspec_lcd_id da=%hu db=%hu dc=%hu", da, db, dc);
}
DECL_COMMAND(command_powerspec_lcd_read_id, "powerspec_lcd_read_id");

#define LCD_CMD (*(volatile uint16_t *)0x60000000)
#define LCD_DATA (*(volatile uint16_t *)0x60020000)

static void
lcd_range(uint8_t reg, uint16_t first, uint16_t last)
{
    LCD_CMD = reg;
    LCD_DATA = first >> 8;
    LCD_DATA = first & 0xff;
    LCD_DATA = last >> 8;
    LCD_DATA = last & 0xff;
}

// Inventor 1.9 panel settings, in factory write order.
static const struct {
    uint8_t command, count, data[16];
} panel_init[] = {
    {0xe0, 15, {0x00, 0x0e, 0x15, 0x06, 0x13, 0x09, 0x3a, 0xac, 0x4f, 0x05, 0x0d, 0x0b, 0x33, 0x3b, 0x0f}},
    {0xe1, 15, {0x00, 0x0e, 0x16, 0x05, 0x13, 0x08, 0x3b, 0x9a, 0x50, 0x0a, 0x13, 0x0f, 0x31, 0x36, 0x0f}},
    {0xc0, 2, {0x10, 0x10}},
    {0xc1, 1, {0x44}},
    {0xc5, 3, {0x00, 0x10, 0x80}},
    {0x36, 1, {0x68}},
    {0x3a, 1, {0x55}},
    {0x21, 0, {0}},
    {0xb0, 1, {0x00}},
    {0xb1, 1, {0xb0}},
    {0xb4, 1, {0x02}},
    {0xb6, 2, {0x02, 0x22}},
    {0xb7, 1, {0xc6}},
    {0xbe, 2, {0x00, 0x04}},
    {0xe9, 1, {0x00}},
    {0xf7, 4, {0xa9, 0x51, 0x2c, 0x82}},
};

// Host waits for each acknowledgement, including before sleep-out delays.
void
command_powerspec_lcd_bars(uint32_t *args)
{
    uint16_t stage = args[0];
    if (stage == 0) {
        gpio_out_setup(GPIO('D', 13), 0);
    } else if (stage == 324) {
        gpio_out_setup(GPIO('D', 13), 1);
    } else if (stage == 1) {
        LCD_CMD = 0x11;
    } else if (stage == 2) {
        for (unsigned int i = 0; i < sizeof(panel_init)/sizeof(panel_init[0]); i++) {
            LCD_CMD = panel_init[i].command;
            for (unsigned int j = 0; j < panel_init[i].count; j++)
                LCD_DATA = panel_init[i].data[j];
        }
        LCD_CMD = 0x11;
    } else if (stage == 325) {
        LCD_CMD = 0x21;
        LCD_CMD = 0x29;
    } else if (stage >= 3 && stage < 323) {
        uint16_t y = stage - 3;
        lcd_range(0x2a, 0, 479);
        lcd_range(0x2b, y, y);
        LCD_CMD = 0x2c;
        for (uint16_t x = 0; x < 480; x++) {
            uint16_t pixel = x < 160 ? 0xf800 : x < 320 ? 0x07e0 : 0x001f;
            if (x < 20 && y < 20)
                pixel = 0xffff;
            LCD_DATA = pixel;
        }
    } else if (stage == 323) {
        LCD_CMD = 0x29; // Display on after all rows are written
    }
    __DSB();
    sendf("powerspec_lcd_bars_ack stage=%hu", stage);
}
DECL_COMMAND(command_powerspec_lcd_bars, "powerspec_lcd_factory_bars stage=%hu");

// Targets are inset far enough that the entire marker lies in a single bar.
void
command_powerspec_lcd_target(uint32_t *args)
{
    static const uint16_t target[][2] = {
        {40, 40}, {439, 40}, {40, 279}, {439, 279}
    };
    uint8_t index = args[0], visible = args[1];
    if (index < 4) {
        uint16_t cx = target[index][0], cy = target[index][1];
        for (int dy = -10; dy <= 10; dy++) {
            lcd_range(0x2a, cx - 10, cx + 10);
            lcd_range(0x2b, cy + dy, cy + dy);
            LCD_CMD = 0x2c;
            for (int dx = -10; dx <= 10; dx++) {
                uint16_t pixel = cx < 160 ? 0xf800 : 0x001f;
                if (visible)
                    pixel = (dx == 0 || dy == 0) ? 0xffff : 0;
                LCD_DATA = pixel;
            }
        }
    }
    __DSB();
    sendf("powerspec_target_done index=%c", index);
}
DECL_COMMAND(command_powerspec_lcd_target,
             "powerspec_lcd_target index=%c visible=%c");

// A white plus on a black tile remains visible on any of the test bars.
void
command_powerspec_lcd_mark(uint32_t *args)
{
    int x = args[0], y = args[1];
    if (x >= 480 || y >= 320)
        return;
    int left = x < 4 ? 0 : x - 4;
    int right = x > 475 ? 479 : x + 4;
    int top = y < 4 ? 0 : y - 4;
    int bottom = y > 315 ? 319 : y + 4;
    lcd_range(0x2a, left, right);
    lcd_range(0x2b, top, bottom);
    LCD_CMD = 0x2c;
    for (int row = top; row <= bottom; row++)
        for (int col = left; col <= right; col++)
            LCD_DATA = (col == x || row == y) ? 0xffff : 0;
    __DSB();
}
DECL_COMMAND(command_powerspec_lcd_mark, "powerspec_lcd_mark x=%hu y=%hu");

// The host owns layout, touch actions and image conversion. Each tile is
// 8x8 pixels, packed two four-bit palette indices per byte, high nibble first.
static uint16_t ui_palette[16];

void
command_powerspec_palette(uint32_t *args)
{
    if (args[0] < 16)
        ui_palette[args[0]] = args[1];
}
DECL_COMMAND(command_powerspec_palette, "powerspec_palette index=%c color=%hu");

void
command_powerspec_tile(uint32_t *args)
{
    unsigned int x = args[0], y = args[1];
    if (x >= 60 || y >= 40 || args[2] != 32)
        return;
    uint8_t *pixels = command_decode_ptr(args[3]);
    lcd_range(0x2a, x * 8, x * 8 + 7);
    lcd_range(0x2b, y * 8, y * 8 + 7);
    LCD_CMD = 0x2c;
    for (unsigned int i = 0; i < 32; i++) {
        LCD_DATA = ui_palette[pixels[i] >> 4];
        LCD_DATA = ui_palette[pixels[i] & 15];
    }
}
DECL_COMMAND(command_powerspec_tile, "powerspec_tile x=%c y=%c data=%*s");

// One window for up to eight adjacent solid tiles. Limit the work per command
// so other MCU tasks can run between bursts.
void
command_powerspec_fill(uint32_t *args)
{
    unsigned int x = args[0], y = args[1], count = args[2], color = args[3];
    if (!count || count > 8 || x + count > 60 || y >= 40 || color >= 16)
        return;
    uint16_t pixel = ui_palette[color];
    lcd_range(0x2a, x * 8, (x + count) * 8 - 1);
    lcd_range(0x2b, y * 8, y * 8 + 7);
    LCD_CMD = 0x2c;
    for (unsigned int i = 0; i < count * 64; i++)
        LCD_DATA = pixel;
}
DECL_COMMAND(command_powerspec_fill, "powerspec_fill x=%c y=%c count=%c color=%c");
