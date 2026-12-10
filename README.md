<img width="64" alt="image" src="https://github.com/user-attachments/assets/f34ca331-fd57-4aa4-839c-8989ebe91951" />

# PowerSpec Ultra 3D Printer
<img width="512" alt="image" src="https://github.com/user-attachments/assets/794f339a-e65d-4496-a407-74defb1fd92a" />


The PowerSpec Ultra 3D printer is quite a strange specimen. It is, by all rights, a clone of several different FlashForge printers, but it seems to use all original parts from FlashForge.

<table>
  <header>
  <tr>
    <th>
      Body: FlashForge Creator Pro 2
    </th>
    <th>
      Mainboard: FlashForge Inventor
    </th>
    <th>
      Hotend: FlashForge Dreamer
    </th>
  </tr>
  <tr>
    <td>
      <img width="256" alt="image" src="https://github.com/user-attachments/assets/db544bee-1c57-426c-8be2-9b53f2c10956" />
    </td>
    <td>
      <img width="250" alt="image" src="https://github.com/user-attachments/assets/e2c9c7c1-b749-4d61-9ea9-151e3f92ed2a" />
    </td>
    <td>
      <img width="250" alt="image" src="https://github.com/user-attachments/assets/ea8536f1-2202-4bf9-a24c-166efa3e792e" />
    </td>
  </tr>
</table>

## Current Status
<table>
  <tr>
    <th>Feature</th>
    <th>Status</th>
  </tr>
  <tr>
    <td>ILI9488</td>
    <td>✔︎</td>
  </tr>
  <tr>
    <td>ADS1118</td>
    <td>✔︎</td>
  </tr>
  <tr>
    <td>WiFi Module</td>
    <td><b>×</b></td>
  </tr>
  <tr>
    <td>Klipper Config</td>
    <td>✔︎</td>
  </tr>
  <tr>
    <td>Prusa Slicer Config</td>
    <td>✔︎</td>
  </tr>
  <tr>
    <td>KlipperScreen Support</td>
    <td>✔︎</td>
  </tr>
</table>

In order to get KlipperScreen support with the ILI9488 a virtual screen device is created and paints the changes. Full screen refresh takes ~1.5 seconds currently 

## Prerequisites 

What you'll need:
- PowerSpec Ultra 3D Printer - Inventor board with STM32F407 variant
- Raspberry Pi (3b/zero 2 minimum)
- SD Card (16gb minimum recommended)
- STLink
- 3 Dupont wires - I had to crimp new ends on mine since dupont wouldnt fit board side and I didnt have the proper housing

# Instructions
These instructions assume that you have already removed the bottom plate covering the electronics. It is not necessary to remove the mainboard from the printer, I only did so for picture purposes. It will need to be plugged into its main power supply in order for the chip to be powered. It will not power via usb like other boards. It is, however, recommended to remove the wifi module, fans and steppers during the flashing process. 

## Step 1 - Flash the RaspberryPi
For Klipper, you will need a host device to control the printer. I recommend using the same device to handle the initial flashing, but any computer with the stlink tool will work. For both of these, I used the Zero 2 W and Raspberry Pi OS Lite 64 Bit. 

## Step 2 - Clone the repo
Login to your device as the printer user. If the host device has a fresh install, you will likely need a few dependencies before you can clone the repo
```
sudo apt install -y build-essential make cmake git
```
Once those packages are available, clone the repo
```
git clone https://github.com/DigitalArtifex/powerspec-ultra-klipper.git &&
cd powerspec-ultra-klipper
```
## Step 3 - Install Dependencies
To simplify this process `tools/install-dependencies.sh` has been provided. Running this script will install the dependencies required to run the klipper virtual screen and the stlink tools package. 

```
sh tools/install-dependencies.sh
```
## Step 4 - Install Klipper Service
First, we need to create a link between this repo and where all other software expects klipper.
```
ln ../powerspec-ultra-klipper ~/klipper
```

Next, we need to create the venv for klipper
```
python3 -m venv ~/klippy-env &&
~/klippy-env/bin/pip install -r ~/klipper/scripts/klippy-requirements.txt
```
Create the `printer_data` folders
```
mkdir -p ~/printer_data/config ~/printer_data/logs ~/printer_data/comms
```

Copy the default printer.cf
```
cp ./profiles/printer.cfg ~/printer_data/config/printer.cfg
```

Now we need to create the service file
```
sudo tee /etc/systemd/system/klipper.service >/dev/null <<EOF
[Unit]
Description=Klipper 3D printer firmware host
After=network.target

[Service]
Type=simple
User=$USER
WorkingDirectory=$HOME/klipper
ExecStart=$HOME/klippy-env/bin/python $HOME/klipper/klippy/klippy.py $HOME/printer_data/config/printer.cfg -l $HOME/printer_data/logs/klippy.log -a $HOME/printer_data/comms/klippy.sock
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF
```
Then, we need to enable klipper, but dont start it yet
```
sudo systemctl daemon-reload
sudo systemctl enable klipper
```

## Step 5 - Build Klipper Firmware
Now, its time to build klipper for the printer.
```
make menuconfig
```
Select `Enable extra low-level configuration options` and set

<table>
  <tr>
    <td>
      <ul>
        <li>
          Microcontroller Architecture - STM32
        </li>
        <li>
          Processor Model - STM32F407
        </li>
        <li>
          Bootloader Offset - No Bootloader
        </li>
        <li>
          Clock Reference - 8MHz Crystal
        </li>
        <li>
          Communication - USB on PA11/PA12
        </li>
      </ul>
    </td>
    <td>
      <img width="500" alt="image" src="https://github.com/user-attachments/assets/b3cdeb2e-c660-47b6-aaa9-f7b689b17e1a" />
    </td>
  </tr>
</table>

Once those are set correctly, press `q` at the main screen to exit with saving, then run make
```
make
```
The resulting file will be placed in `out/klipper.bin`

## Step 6 - Initial Flashing
<table>
  <tr>
    <td>
      First, since there are several variations and numerous clones, you will need to pay attention to the pin listing on your device or in the manual.
      We will need to connect the SWDIO, SWCLK and a common ground for communication. <i>We will not be connecting the power pins</i> as each device will have their own power supplies.
    </td>
    <td width=250>
      <img width="500" align="top" alt="image" src="https://github.com/user-attachments/assets/b35a057d-970b-454e-99ee-2d68ad63f6e3" />
    </td>
  </tr>
  <tr>
    <td>
      Next, locate the SD card module on the printer mainboard. The connector we will be targeting is an unpopulated connector just next to it. Closest to the SD Card module is the SWCLK pin, middle pin is SWDIO and the furthest from is the GROUND. 
    </td>
    <td width=250>
      <img width="500" align="center" alt="image" src="https://github.com/user-attachments/assets/73f5e177-da60-4b29-bb1b-ad3461e51afa" />
    </td>
  </tr>
  <tr>
    <td>
      3 Duponts will not fit in the connector and I did not have the proper housing, so I did have to put bare 2mm headers on the other end of my Duponts and insulated them from each other with paper
    </td>
    <td width=250>
      <img width="1000" height="750" alt="image" src="https://github.com/user-attachments/assets/c58ac827-7984-418b-b1fe-f48ad0f75c03" />
    </td>
  </tr>
  <tr>
    <td>
      Since the chip will not power from USB, we will need to keep the power connected from the original power supply. To avoid interference, it is recommended to disconnect the other cables and the wifi module.
    </td>
    <td width=250>
      <img width="604" height="604" alt="image" src="https://github.com/user-attachments/assets/5b9bf655-6791-47ac-a9cf-0de8749ba5f6" />
    </td>
  </tr>
  <tr>
    <td>
      <p>Test that the STLink module can communicate using st-info</p>
      <i>sudo st-info --probe</i>
      <p></p>
      <p>If it is successful, it should show the chip info and ID. If it is not, check your wiring. Make sure your ground connection is good and you didnt swap SWDIO/SWCLK</p>
      <p>If you would like, you can also dump the current firmware in case anything goes wrong in the next steps</p>
      <i>sudo st-flash read powerspec-ultra-original.bin 0x08000000 0x100000
    </td>
    <td width=250>
      <img width="875" height="390" alt="image" src="https://github.com/user-attachments/assets/32295f1b-09ea-4d79-8385-07dd67c72c4a" />
    </td>
  </tr>
  <tr>
    <td>
      <p>Now, we are ready to flash the initial klipper firmware. Don't worry, this is a one-time deal. Updating will only require a USB connection.</p>
      <i>sudo st-flash --reset write ./out/klipper.bin 0x08000000</i>
    </td>
    <td width=250>
      <img width="985" height="274" alt="image" src="https://github.com/user-attachments/assets/db1a96f0-af78-4b80-abd3-84cb9009a7ec" />
    </td>
  </tr>
  <tr>
    <td>
      <p>
        Power down the printer, disconnect the USB from the printer, then disconnect the wires to the STLink. In that order.
      </p>
      <p>If you disconnected the rest of the wires as recommended, it is now time to put them back together. However, if you're using my photo as a reference there is one minor correction, as pointed out. I bought this printer used and it had originally come with the parts fan wire connected directly to 24v. That line should go into the first FAN slot.
      </p>
    </td>
    <td width=250>
      <img width="999" height="751" alt="image" src="https://github.com/user-attachments/assets/f5beb25c-938a-4a52-936e-6e1a4a2aaf95" />
    </td>
  </tr>
</table>

# Updating
As promised, updating the firmware is simple and no STLink needed. We can use the provided tool to pull new changes, make, enter DFU mode and flash automatically.
```
cd ~/klipper
bash ./tools/stm32f407_update.sh
```

# Using kiauh
It is possible to use kiauh to streamline the software install and installing of other packages and even flashing update firmware. Simply go into the settings and add this repo as a klipper source. 

However, you will still need to follow the flashing instructions with an STLink for the initial flash. You will also need to stop the klipper service and run `~/klipper/tools/stm32f4_enable_dfu.sh` prior to using kiauh to update. Otherwise it will fail.

# Slicers
With manual setup, you can use any slicer that supports klipper flavor gcode. However, a default PrusaSlicer profile is provided as `./profiles/powerspec-ultra.ini`
