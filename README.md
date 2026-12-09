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
    <td>Klipper Config</td>
    <td>✔︎</td>
  </tr>
  <tr>
    <td>ADS1118 Support</td>
    <td>✔︎</td>
  </tr>
  <tr>
    <td>KlipperScreen Support</td>
    <td>✔︎</td>
  </tr>
  <tr>
    <td>ILI9488</td>
    <td>✔︎</td>
  </tr>
</table>

In order to get KlipperScreen support with the ILI9488 a virtual screen device is created and paints the changes. Full screen refresh takes ~1.5 seconds currently 

## Prerequisites 

What you'll need:
- PowerSpec Ultra 3D Printer - Inventor board with STM32F407 variant
- Raspberry Pi (3b/zero 2 min)
- STLink
- 3 Dupont wires - I had to crimp new ends on mine since dupont wouldnt fit board side and I didnt have the proper housing
- Allen keys (metric)
