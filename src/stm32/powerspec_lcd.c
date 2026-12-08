// Identify the PowerSpec/FlashForge parallel LCD on Inventor ControlBoard v0.4.
// Distributed under the GNU GPLv3 license.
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
