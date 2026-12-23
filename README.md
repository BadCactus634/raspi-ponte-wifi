# raspi-ponte-wifi

A Raspberry Pi 3 that turns a WiFi network with a **captive portal** into an Ethernet
socket you can plug into a switch, with NAT. Meant for networks such as student halls,
hotels or campuses, where you sign in on a web page (here a **Cisco ISE guest portal**)
and every device counts: you can connect anything behind the Pi, and the portal sees
a single device.

The script names, configuration keys and on screen messages are in Italian ("ponte" means bridge).

```
WiFi with captive portal  )))  wlan0 [Raspberry Pi, NAT] eth0 ---- switch ---- PC, console, ...
                                                         10.42.0.1      DHCP 10.42.0.x
```

With a USB WiFi dongle the Pi is also an access point:

```
WiFi with captive portal  )))  wlwan (dongle) [Raspberry Pi, NAT] eth0 ---- switch
                                                                  wlap (internal chip) )))  phones, laptops
                                                                  10.42.1.1   DHCP 10.42.1.x
```

## What it does

- **WiFi to Ethernet bridge with NAT, DHCP and DNS**, all with NetworkManager in
  `shared` mode: no hand written iptables rules or separate dnsmasq. Only the optional
  access point uses hostapd (see below for why).
- **Automatic captive portal login** (`portale-login`): every 2 minutes, and every
  time WiFi reconnects, it checks that it is online and, if not, signs in again
  as a browser would.
- **Status screen** on a 3.5" SPI display (480x320, ILI9486): internet, WiFi signal,
  current traffic, VPN status, connected devices, temperature, RAM, uptime,
  undervoltage. Light colours and large type, readable from a distance. It is a bash
  script writing to the console: nothing to install. It is always on, except between
  `SCHERMO_SPENTO_DALLE` and `SCHERMO_SPENTO_ALLE` (for example 23:00-07:30), when it
  goes black; with `SCHERMO_ACCESO_PER` above 0 it also turns off after that many seconds
  without changes. **While there is a fault it stays on anyway**: offline, WiFi or
  cable disconnected, a VPN not answering, undervoltage, CPU at 80 °C (the red entries).
  The panel backlight is hard wired: only the pixels turn off.
- **Access point (optional)**: with a USB WiFi dongle, the dongle is the client of the
  network and the internal chip of the Pi broadcasts your own WiFi, with NAT and DHCP like
  the switch. See [Access point](#access-point-with-a-usb-dongle).
- **WireGuard VPN (optional)**: the Pi connects to a WireGuard server and from there you
  can reach the switch, even if the WiFi network lets nothing in from outside.
  See [VPN](#vpn).
- **WiFi guard** (`ponte-guardia`): the WiFi chip of the Pi 3 hangs now and then, and
  NetworkManager cannot reconnect until power is removed. If the client interface
  (wlan0, or the dongle) stays without a network (not connected, no IP, or a silent
  gateway) the guard reconnects WiFi after 20 s, reloads the driver (`brcmfmac`, or the
  dongle's) after 60 s and reboots the Pi after 120 s, but only if it has been up for at
  least 10 minutes. No internet with a reachable gateway is not a fault of the Pi, and
  there the guard touches nothing. Before rebooting it saves the logs to
  `/var/log/ponte-guardia.log`, on the real SD card.
- **Power cut resilience**: hardware watchdog, logs in RAM, automatic updates off
  and, at the end, a read only SD card (overlay in RAM).
- **Hands free installation**: you prepare the SD card on the PC and at first boot the Pi
  configures itself, then reboots.

## Hardware

- Raspberry Pi 3 (tested on Raspberry Pi OS Lite Trixie 64 bit, 2026-10-06).
  The 3B has 2.4 GHz WiFi only, the 3B+ also 5 GHz.
- A **good** microSD card (SanDisk, Samsung...): with a poor one the data corrupts by
  itself after writing, and the Pi blinks 7 times (kernel not found).
- Optional: a generic "3.5inch RPi Display" 480x320, ILI9486 + XPT2046 touch
  (MPI3501 / Waveshare 3.5" A clone). Touch is not used.

## The captive portal

`portale-login` is written for the **Cisco ISE guest portal** ("Central Web Auth").
The flow, reconstructed by looking at the pages:

1. the HTTP probe (`generate_204`) is intercepted: a 200 answer with `Location` and
   meta refresh to `https://<portal>:8443/portal/gateway?...`;
2. login page (`PortalSetup.action`): a `LoginSubmit.action` form with the fields
   `token`, `portal`, `user.username`, `user.password`;
3. zero or more pages with a single "Continue" button (`Continue.action?from=...`):
   - `MAX_DEVICES`: the account already has the maximum number of devices and the portal
     **deletes the one registered the longest ago** to make room for the Pi (the script
     logs it);
   - `POST_ACCESS_BANNER`: the welcome message;
4. "Success" page, then an AJAX POST to `DoCoA.action` (reauthorisation,
   *Change of Authorization*). **This is the step that really turns internet on**:
   without it the portal says "Success" but nothing loads.

Details that cost time:

- the portal answers **404 to curl**: a browser user agent is needed;
- the portal hostname does not need to be written anywhere, because the script reads it
  from the redirect;
- the portal name resolves **only with the DNS handed out by the network's DHCP**: a public DNS
  forced in the profile (`ipv4.dns` with `ignore-auto-dns`) answers NXDOMAIN, and then neither
  `portale-login` nor the clients of the AP and the switch (which use the Pi's dnsmasq, in turn
  forwarding to that DNS) can open the page. Leave automatic DNS on the profile of the main
  network; `portale-login` still falls back to the DHCP DNS for its own login.

After the first login the Pi stays **registered**: if WiFi drops and comes back, even after
a power cut, the network recognises its MAC and it is online at once. The script is needed
when the registration expires.

With a different portal (Fortinet, pfSense, UniFi...) the only thing to rewrite is
`portale-login`: the rest works the same. To see the flow of your portal:
`curl -s -D - http://connectivitycheck.gstatic.com/generate_204`.

## Files

| File | What it does |
|---|---|
| `setup.sh` | Installs and configures everything: NetworkManager connections, login, screen, watchdog, logs in RAM |
| `ponte.conf.example` | Configuration: SSID, portal credentials, MAC to clone, LAN address, screen, VPN |
| `portale-login` | Automatic login on the Cisco ISE captive portal |
| `ponte-schermo` | Status page on the small screen (tty1) |
| `ponte-guardia` | Repairs WiFi when the chip hangs: reconnect, reload driver, reboot |
| `ponte-reti` | Moves to another known WiFi network if the current one has no internet for 30 s |
| `strumenti/aggiungi-rete.sh` | Adds a backup WiFi network, also with a read only SD card |
| `strumenti/prova-reti.sh` | Tests the `ponte-reti` logic with a fake `nmcli`, no hardware |
| `wifi-ap.sh` | WiFi interfaces: which one is client and, with a dongle, access point; portal dispatcher |
| `ponte-ap` | Access point with hostapd: address, NAT, firewall, DHCP/DNS (started by `ponte-ap.service`) |
| `strumenti/installa-a-caldo.sh` | Updates a running bridge with a read only SD card, without rebooting |
| `strumenti/controlla-prima-del-deploy.sh` | From the PC, before a live deploy: files and syntax fine, bridge reachable; if it is offline it says so and the deploy is postponed |
| `primo-avvio/user-data.example` | cloud-init: user, SSH key, time zone; runs `setup.sh` at first boot |
| `primo-avvio/network-config` | cloud-init must not configure any interface |
| `strumenti/prepara-img.py` | Puts the configuration inside the `.img` image, before writing it |
| `strumenti/scrivi-sd.ps1` | Writes the image to the SD card from Windows and verifies it with SHA256 |
| `ripristino/` | How to rebuild the bridge from scratch if the SD card dies: `RIPRISTINO.md` step by step, `ricrea.sh` (data partition, OctoPrint, Kuma heartbeat), cleaned copies of the real files, references |

## Installation

### 1. Configuration

```bash
cp ponte.conf.example ponte.conf                       # SSID and portal credentials
cp primo-avvio/user-data.example primo-avvio/user-data # password hash and SSH key
openssl passwd -6 'your-password'                      # -> passwd field of user-data
```

The small screen needs the goodtft overlay, which is not included here. Put it
next to `setup.sh`:

```bash
curl -L -o tft35a.dtbo https://github.com/goodtft/LCD-show/raw/master/usr/tft35a-overlay.dtb
```

Without this file `setup.sh` skips the screen, and the rest works the same.

### 2a. SD card prepared on the PC (recommended)

1. Download Raspberry Pi OS Lite 64 bit and unpack it (`.img`).
2. Prepare a folder holding `user-data`, `network-config` and a `ponte/` subfolder
   with `setup.sh`, `portale-login`, `ponte-schermo`, `ponte-guardia`, `ponte-reti`,
   `wifi-ap.sh`, `ponte-ap`, `ponte.conf` and `tft35a.dtbo`.
3. Put it inside the image and write it to the SD card:

   ```bash
   pip install pyfatfs "setuptools<80"
   python strumenti/prepara-img.py raspios-lite.img ponte.img folder/
   ```

   Then, from an administrator PowerShell (or with Raspberry Pi Imager, using the
   custom image):

   ```powershell
   Get-Disk     # find the SD card number, and check it twice
   .\strumenti\scrivi-sd.ps1 -Img ponte.img -Disk N -Log scrivi.log
   ```

4. Remove the SD card, insert it again and check that the files are still there and intact.

Put the files inside the image instead of copying them to the written card: this way Windows
never touches the mounted partition. At first boot cloud-init moves `ponte/` to
`/root/ponte` (the credentials leave the FAT partition, readable by anyone holding the
card), runs `setup.sh` and reboots. The log stays in `/var/log/ponte-setup.log`.

### 2b. On an already installed Raspberry Pi OS

```bash
scp ponte.conf setup.sh portale-login ponte-schermo ponte-guardia ponte-reti wifi-ap.sh ponte-ap tft35a.dtbo pi@raspberrypi.local:~/ponte/
ssh pi@raspberrypi.local 'sudo bash ~/ponte/setup.sh && sudo poweroff'
```

### 3. Power on

> **Do the first boot on site, or with the network cable unplugged.** From that moment
> the Pi is a DHCP server on eth0: plugged into a home router, it would hand out
> addresses on your network.

Connect eth0 to the switch and power on. The first boot takes 2-3 minutes, reboot
included. Then the devices on the switch get a 10.42.0.x address.

### 4. Read only SD card (once everything works)

```bash
sudo raspi-config nonint do_overlayfs 0 && sudo reboot   # enable
sudo raspi-config nonint do_overlayfs 1 && sudo reboot   # disable, to change something
```

With the overlay on, every change is lost at reboot: before changing something,
disable it and reboot.

## VPN

With `VPN_CHIAVE_PRIVATA` filled in `ponte.conf`, `setup.sh` creates the NetworkManager
connection `wg-ponte`. NetworkManager has WireGuard built in, so `wireguard-tools` is not
needed. The Pi calls the server: nothing has to come in from the WiFi, and a 25 s keepalive
keeps the network's NAT open.

- Only `VPN_RETI` goes through the tunnel, not all traffic: internet stays on WiFi,
  and another router behind the bridge with its own VPN (for example to the same
  server) goes out through NAT as before, without ending up inside this tunnel.
- On the server, the Pi peer gets `AllowedIPs = <VPN_INDIRIZZO>, 10.42.0.0/24` and a
  route to 10.42.0.0/24; on the client you connect from, add 10.42.0.0/24 to
  `AllowedIPs`. Networks must not overlap: 10.42.0.0/24 must not be used elsewhere in the VPN.
- The `nm-shared-eth0` table that NetworkManager creates for the switch rejects new
  connections not coming from the switch. The script
  `/etc/NetworkManager/dispatcher.d/91-ponte-vpn` adds
  `iifname wg-ponte oifname eth0 accept` at every activation, because NM recreates the
  table every time.
- `VPN_CONTROLLI` (`name=address ...`) lists the addresses the screen probes every 30 s,
  on the VPN line.

To add or change it on an installed bridge with a read only SD card, without disabling
the overlay or rebooting, use `strumenti/installa-a-caldo.sh`: copy to the Pi, in one
folder, the script, `ponte.conf`, `ponte-schermo`, `ponte-guardia`, `portale-login`,
`ponte-reti`, `wifi-ap.sh`, `ponte-ap` and `setup.sh`, then
`sudo systemd-run --unit installa-a-caldo bash installa-a-caldo.sh <folder>`
(better from a PC connected to the switch, where SSH does not drop when WiFi
reconnects). It writes both to `/` and under `/media/root-ro` and finally deletes the
copy of `ponte.conf`. Last it sets up the WiFi interfaces (`wifi-ap.sh --subito`): if
the bridge does not come back online it reboots before touching the SD card, and restarts
as it was.

Before running it, from the PC: `bash strumenti/controlla-prima-del-deploy.sh` (or `--solo-file` without network).
It checks files and syntax, then tries ping and SSH to the bridge (`pi@10.42.0.1`, or the address given as argument).
With the bridge offline it exits with code 2 and says to postpone: a live deploy is done only with the bridge powered and
reachable, and is followed with `journalctl -fu installa-a-caldo`.

## Access point with a USB dongle

The WiFi chip of the Pi 3 can be an access point, but not together with a client on another
channel; many cheap USB dongles (for example the TP-Link TL-WN722N v2/v3, RTL8188EUS,
driver `rtl8xxxu`) can only be clients. So the roles are swapped: the dongle connects to the
WiFi network and the internal chip is the access point.

In `ponte.conf`: `WIFI_USB_MAC` (the dongle MAC, `cat /sys/class/net/wlan1/address`),
`AP_SSID`, `AP_PSK`, `AP_CANALE`, `AP_IP`. The `hostapd` package is needed (`setup.sh`
installs it; on a bridge with a read only SD card remove the overlay first). `wifi-ap.sh` then:

- gives the interfaces fixed names with two `.link` files by permanent MAC: `wlwan` the
  dongle, `wlap` the internal chip, whatever order they appear in at boot;
- makes the dongle present itself to the network with the **internal chip's MAC** (or
  `MAC_CLONATO`): the portal recognises the already registered Pi, with no new login and no
  extra device counted;
- takes `wlap` away from NetworkManager and writes `/etc/ponte/hostapd.conf` (WPA2,
  `WPA-PSK` only, `wmm_enabled=1`); the AP has its own MAC, derived from the chip's;
- enables `ponte-ap.service`, which gives `wlap` the address `AP_IP`, does NAT to the
  dongle, runs a dnsmasq for WiFi only and then hostapd. The nftables table `ponte-ap`
  closes the VPN to WiFi clients and lets only replies into the WiFi, as for the switch;
  the dispatcher `92-ponte-ap` lets it into the switch;
- writes `/etc/ponte/rete.conf`, from which guard, screen and login read the client interface.

Why not NetworkManager, which can also do an AP: NetworkManager 1.52 passes
`WPA-PSK WPA-PSK-SHA256` to wpa_supplicant even with PMF off. The BCM43430 firmware sends
its own beacon with PSK only, while message 3/4 of the handshake lists both: Android 15
sees the difference and disconnects right after 3/4, showing the network as "saved" and not
"wrong password". With PMF on, instead, the chip refuses the keys themselves
("key setting validation failed").

The screen counts wired and WiFi devices together (`Connessi 4 dispositivi (cavo 3, WiFi 1)`, 4 devices: 3 wired, 1 WiFi) and shows "AP down" in red on the LAN line.
The guard watches the client interface only: if the AP crashes, `ponte-ap.service` restarts
by itself.

Two lessons learned the hard way, which `wifi-ap.sh --subito` avoids:

- never `unbind`/`bind` the dongle while it is connected: it froze the kernel
  (ping answers, SSH never reaches the banner, and the watchdog does not fire);
- after renaming the interfaces, wpa_supplicant looks for the old name ("Could not
  connect to kernel driver"): restart it and NetworkManager.

## More WiFi networks

`setup.sh` creates the main network (`ponte-wifi`, priority 100, with the portal login).
You can save others: a phone hotspot, another home network. They are NetworkManager profiles
`ponte-wifi-*`, priority below 100, without captive portal (login and dispatcher apply to
`ponte-wifi` only).

`ponte-reti` (service `ponte-reti.service`) switches by itself:

- if the current network has **no internet for 30 s** (or WiFi is not connected) and another
  known network is **visible** (scan with `nmcli dev wifi list --rescan yes`), it moves to it and
  **stays as long as it works**. There is no periodic return to the main one;
- when that one too loses internet, or disappears, it tries the next visible known one, in
  rotation (from the highest priority, then over again; with two networks it goes back to the main one);
- **weak signal**: if the current signal stays below `SEGNALE_MIN` (nmcli %: 60 is about -70 dBm,
  50 = -75, 30 = -85; default 60: the guard saw the gateway go silent with signals between -67 and -75 dBm)
  for `SEGNALE_DOPO` (20 s) and another known visible access point is above the threshold and at least
  `SEGNALE_MARGINE` (15) points better, it moves there. This also applies to another access point of the
  **same** network (the Pi does not roam by itself: a network with several access points, like a student
  hall, keeps it attached to a distant one until it drops). With a single visible access point nothing
  changes; at least a minute passes between two signal searches, and after switching it stays while the
  signal is good and internet works. Signal is measured with `iw dev <interface> link` (dBm) or
  `nmcli -f IN-USE,SIGNAL`;
- on the main network, before switching, a portal login runs (at 10 s);
- no frantic loops: one switch at a time, at least 10 s between attempts, and if no network has
  internet it keeps rotating every 30 s with a single log message every 5 minutes;
- after each switch the `wg-ponte` VPN restarts; NAT and DHCP on the switch and the AP do not change (they are bound to the client interface, not to the network);
- the log is in the journal (`journalctl -t ponte-reti`) and, at most every half hour, in
  `/var/log/ponte-guardia.log` on the real SD card.

`ponte-guardia` reconnects the network **in use** (also a backup one), not always the main one.
Thresholds can be changed with `/etc/ponte/reti.conf` (`SENZA_INTERNET_DOPO`, `PAUSA`, ...).

Phone hotspot: the Pi 3B only sees **2.4 GHz**. On Android set the hotspot band to 2.4 GHz;
on iPhone turn on "Maximize Compatibility". The phone must be visible (not hidden), with WPA2
(or mixed WPA2/WPA3). Mind your mobile data: if the Pi moves to the hotspot, everything behind
the switch uses the phone's data.

### Adding a network

On a new installation, in `ponte.conf` (`WIFI2_SSID`, `WIFI2_PSK`, `WIFI2_PRIORITA`, up to
`WIFI9_`). On a running bridge, also with a read only SD card:

```bash
scp strumenti/aggiungi-rete.sh pi@10.42.0.1:/tmp/       # from a PC on the switch
ssh pi@10.42.0.1
sudo bash /tmp/aggiungi-rete.sh "Network name" - 50     # '-' = you type the password, it stays out of history
nmcli -t -f NAME,TYPE con show | grep wifi              # ponte-wifi and ponte-wifi-<name>
```

The script creates the profile on the client interface (`/etc/ponte/rete.conf`), writes it also
to the real SD card (`mount -o remount,rw /media/root-ro`, copy from `/run`, `sync`, read only
again) and, if the Pi is not connected, connects at once. It does not print the password. For
hidden networks `NASCOSTA=1`, to connect at once even while online `ATTIVA=1`. Remove it with
`sudo nmcli con delete id ponte-wifi-<name>` (and, with the overlay, removing the file in
`/media/root-ro/etc/NetworkManager/system-connections/` after a remount rw).

On an installed bridge, `ponte-reti` arrives with `strumenti/installa-a-caldo.sh`
(copy `ponte-reti` into the folder too). If the `ponte-guardia` on the Pi has local changes
(for example the OctoPrint check) the script stops: bring them back into the repository first.
`bash strumenti/prova-reti.sh` tests the selection logic with a fake `nmcli`.

## Useful commands

Over SSH to `10.42.0.1`, from a PC connected to the switch:

```bash
nmcli con show --active                 # ponte-wifi, ponte-lan and wg-ponte active?
cat /run/ponte-schermo-vpn/*            # last result of the VPN checks
journalctl -t portale-login             # login results
journalctl -t ponte-guardia             # WiFi faults and repairs
cat /var/log/ponte-guardia.log          # logs saved before the guard reboots
sudo /usr/local/sbin/portale-login      # force an attempt now
ls /run/portale-login/                  # portal pages of the last attempt (p0..p5.html)
sudo cat /dev/fb0 > screen.raw          # "picture" of the small screen (RGB565, 480x320)
```

## Alternatives to the automatic login

- **By hand**: from a PC on the switch open `http://neverssl.com`: the portal authenticates
  the Pi, so the whole LAN.
- **Cloned MAC**: put in `MAC_CLONATO` the MAC of an already registered device.
  On a phone use the *private* MAC it uses for that network, not the hardware one.
  That device must then stop connecting to the network, because two equal MACs kick
  each other out.

## Security

See [SECURITY.md](SECURITY.md).

## Credits

Designed by **Stefano Rossi**, [natmus.net](https://natmus.net), [@BadCactus634](https://github.com/BadCactus634).

## License

Non commercial use, [PolyForm Noncommercial 1.0.0](LICENSE): selling it or using it in commercial products needs the author's written permission. The `tft35a.dtbo` overlay is from [goodtft/LCD-show](https://github.com/goodtft/LCD-show) and is not included.
