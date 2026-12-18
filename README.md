# raspi-ponte-wifi

Un Raspberry Pi 3 che trasforma una rete WiFi con **captive portal** in una presa
Ethernet da collegare a uno switch, con NAT. Pensato per reti tipo studentato, hotel
o campus, dove ci si autentica da una pagina web (qui un **Cisco ISE guest portal**)
e ogni dispositivo conta: dietro al Pi puoi collegare tutto quello che vuoi, e il
portale vede un dispositivo solo.

```
WiFi con captive portal  )))  wlan0 [Raspberry Pi, NAT] eth0 ---- switch ---- PC, console, ...
                                                       10.42.0.1      DHCP 10.42.0.x
```

Con una chiavetta WiFi USB il Pi fa anche da access point:

```
WiFi con captive portal  )))  wlwan (chiavetta) [Raspberry Pi, NAT] eth0 ---- switch
                                                                     wlap (chip interno) )))  telefoni, portatili
                                                                     10.42.1.1   DHCP 10.42.1.x
```

## Cosa fa

- **Ponte WiFi → Ethernet con NAT, DHCP e DNS**, tutto con NetworkManager in
  modalità `shared`: niente regole iptables a mano o dnsmasq separato. Solo l'access
  point facoltativo usa hostapd (vedi sotto il perché).
- **Login automatico sul captive portal** (`portale-login`): ogni 2 minuti, e ogni
  volta che il WiFi si riconnette, controlla di essere online e, se non lo è, rifà
  il login come farebbe un browser.
- **Schermino di stato** su un display SPI da 3,5" (480x320, ILI9486): internet,
  segnale WiFi, traffico del momento, stato della VPN, dispositivi collegati, temperatura,
  RAM, uptime, sottotensione. Colori chiari e carattere grande, per leggerlo da lontano. È uno script
  bash che scrive sulla console: niente da installare. È sempre acceso, tranne nella
  fascia `SCHERMO_SPENTO_DALLE`-`SCHERMO_SPENTO_ALLE` (per esempio 23:00-07:30) in cui
  diventa nero; con `SCHERMO_ACCESO_PER` sopra 0 si spegne anche dopo quei secondi
  senza cambiamenti. **Con un guasto in corso resta acceso comunque**: offline, WiFi o
  cavo scollegati, una VPN che non risponde, sottotensione, CPU a 80 °C (le voci in
  rosso). La retroilluminazione del pannello è collegata fissa: si spengono i pixel.
- **Access point (facoltativo)**: con una chiavetta WiFi USB la chiavetta fa il client
  della rete e il chip interno del Pi trasmette una rete WiFi tua, con NAT e DHCP come
  lo switch. Vedi [Access point](#access-point-con-una-chiavetta).
- **VPN WireGuard (facoltativa)**: il Pi si collega a un server WireGuard e da lì si
  raggiunge lo switch, anche se la rete WiFi non lascia entrare niente da fuori.
  Vedi [VPN](#vpn).
- **Guardia del WiFi** (`ponte-guardia`): il chip WiFi del Pi 3 ogni tanto si pianta,
  e NetworkManager non riesce più a ricollegarsi finché non si stacca la corrente.
  Se la scheda client (wlan0, o la chiavetta) resta senza rete (non collegata, senza IP
  o col gateway muto) la guardia ricollega il WiFi dopo 20 s, ricarica il driver della
  scheda (`brcmfmac`, o quello della chiavetta) dopo 60 s e riavvia il Pi
  dopo 120 s, ma solo se è acceso da almeno 10 minuti. Internet che non va col
  gateway raggiungibile non è un guasto del Pi, e lì la guardia non tocca niente. Prima
  del riavvio salva i log in `/var/log/ponte-guardia.log`, sulla SD vera.
- **Resistenza ai blackout**: watchdog hardware, log in RAM, aggiornamenti automatici
  spenti e, alla fine, SD in sola lettura (overlay in RAM).
- **Installazione senza mani**: si prepara la SD dal PC e al primo avvio il Pi si
  configura da solo, poi si riavvia.

## Hardware

- Raspberry Pi 3 (provato su Raspberry Pi OS Lite Trixie 64 bit, 2026-10-06).
  Il 3B ha il WiFi solo a 2,4 GHz, il 3B+ anche a 5 GHz.
- Una microSD **buona** (SanDisk, Samsung...): con una scheda scadente i dati si
  rovinano da soli dopo la scrittura, e il Pi lampeggia 7 volte (kernel non trovato).
- Facoltativo: display generico "3.5inch RPi Display" 480x320, ILI9486 + touch
  XPT2046 (clone MPI3501 / Waveshare 3.5" A). Il touch non viene usato.

## Il captive portal

`portale-login` è scritto per il **Cisco ISE guest portal** ("Central Web Auth").
Il flusso, ricostruito guardando le pagine:

1. la richiesta HTTP di prova (`generate_204`) viene intercettata: risposta 200 con
   `Location` e meta refresh verso `https://<portale>:8443/portal/gateway?...`;
2. pagina di login (`PortalSetup.action`): un modulo `LoginSubmit.action` con i
   campi `token`, `portal`, `user.username`, `user.password`;
3. zero o più pagine con un solo pulsante "Continue" (`Continue.action?from=...`):
   - `MAX_DEVICES`: l'account ha già il massimo dei dispositivi e il portale
     **cancella quello registrato da più tempo** per fare posto al Pi (lo script
     lo scrive nel log);
   - `POST_ACCESS_BANNER`: il messaggio di benvenuto;
4. pagina "Success", poi una POST AJAX a `DoCoA.action` (riautorizzazione,
   *Change of Authorization*). **È il passo che fa partire davvero internet**:
   senza, il portale dice "Success" ma non si naviga.

Due dettagli che fanno perdere tempo:
- il portale risponde **404 a curl**: serve un user-agent da browser;
- l'hostname del portale non va scritto da nessuna parte, perché lo script lo
  ricava dal redirect.
- il nome del portale si risolve **solo col DNS passato dal DHCP della rete**: un DNS pubblico
  forzato nel profilo (`ipv4.dns` con `ignore-auto-dns`) risponde NXDOMAIN, e allora né
  `portale-login` né i client dell'AP e dello switch (che usano il dnsmasq del Pi, a sua volta
  inoltrato a quel DNS) riescono ad aprire la pagina. Lascia il DNS automatico sul profilo della
  rete principale; `portale-login` ha comunque un ripiego col DNS del DHCP per il proprio login.

Dopo il primo login il Pi resta **registrato**: se il WiFi cade e torna, anche dopo
un blackout, la rete lo riconosce dal MAC ed è subito online. Lo script serve
quando la registrazione scade.

Con un portale diverso (Fortinet, pfSense, UniFi...) l'unica cosa da riscrivere
è `portale-login`: il resto funziona uguale. Per vedere il flusso del tuo portale:
`curl -s -D - http://connectivitycheck.gstatic.com/generate_204`.

## File

| File | Cosa fa |
|---|---|
| `setup.sh` | Installa e configura tutto: connessioni NetworkManager, login, schermo, watchdog, log in RAM |
| `ponte.conf.example` | Configurazione: SSID, credenziali del portale, MAC da clonare, indirizzo LAN, schermo, VPN |
| `portale-login` | Login automatico sul captive portal Cisco ISE |
| `ponte-schermo` | Pagina di stato sullo schermino (tty1) |
| `ponte-guardia` | Ripara il WiFi quando il chip si pianta: ricollega, ricarica il driver, riavvia |
| `ponte-reti` | Passa a un'altra rete WiFi nota se quella in uso resta 30 s senza internet |
| `strumenti/aggiungi-rete.sh` | Aggiunge una rete WiFi di riserva, anche con la SD in sola lettura |
| `strumenti/prova-reti.sh` | Prova la logica di `ponte-reti` con `nmcli` finto, senza hardware |
| `wifi-ap.sh` | Schede WiFi: chi fa il client e, con una chiavetta, l'access point; dispatcher del portale |
| `ponte-ap` | Access point con hostapd: indirizzo, NAT, firewall, DHCP/DNS (lo lancia `ponte-ap.service`) |
| `strumenti/installa-a-caldo.sh` | Aggiorna un ponte acceso con la SD in sola lettura, senza riavvio |
| `strumenti/controlla-prima-del-deploy.sh` | Dal PC, prima del deploy a caldo: file e sintassi a posto, ponte raggiungibile; se il ponte e' offline lo dice e il deploy si rimanda |
| `primo-avvio/user-data.example` | cloud-init: utente, chiave SSH, fuso orario; lancia `setup.sh` al primo avvio |
| `primo-avvio/network-config` | cloud-init non deve configurare nessuna interfaccia |
| `strumenti/prepara-img.py` | Mette la configurazione dentro l'immagine `.img`, prima di scriverla |
| `strumenti/scrivi-sd.ps1` | Scrive l'immagine sulla SD da Windows e la verifica con SHA256 |
| `ripristino/` | Ricetta per rifare il ponte da zero se la SD si rompe: `RIPRISTINO.md` passo-passo, `ricrea.sh` (partizione dati, OctoPrint, battito Kuma), copie dei file reali ripulite, riferimenti |

## Installazione

### 1. Configurazione

```bash
cp ponte.conf.example ponte.conf                       # SSID e credenziali del portale
cp primo-avvio/user-data.example primo-avvio/user-data # hash della password e chiave SSH
openssl passwd -6 'la-tua-password'                    # -> campo passwd di user-data
```

Per lo schermino serve l'overlay di goodtft, che non è incluso qui. Va messo
accanto a `setup.sh`:

```bash
curl -L -o tft35a.dtbo https://github.com/goodtft/LCD-show/raw/master/usr/tft35a-overlay.dtb
```

Senza questo file `setup.sh` salta lo schermo, e il resto funziona lo stesso.

### 2a. SD pronta dal PC (consigliato)

1. Scarica Raspberry Pi OS Lite 64 bit e decomprimila (`.img`).
2. Prepara una cartella con dentro `user-data`, `network-config` e una sottocartella
   `ponte/` con `setup.sh`, `portale-login`, `ponte-schermo`, `ponte-guardia`, `ponte-reti`,
   `wifi-ap.sh`, `ponte-ap`, `ponte.conf` e `tft35a.dtbo`.
3. Mettila dentro l'immagine e scrivila sulla SD:

   ```bash
   pip install pyfatfs "setuptools<80"
   python strumenti/prepara-img.py raspios-lite.img ponte.img cartella/
   ```

   Poi, da un PowerShell amministratore (oppure con Raspberry Pi Imager, usando
   l'immagine personalizzata):

   ```powershell
   Get-Disk     # trova il numero della SD, e controllalo due volte
   .\strumenti\scrivi-sd.ps1 -Img ponte.img -Disk N -Log scrivi.log
   ```

4. Estrai la SD, reinseriscila e controlla che i file siano ancora lì e integri.

Metti i file dentro l'immagine invece di copiarli sulla SD già scritta: così Windows
non tocca mai la partizione montata. Al primo avvio cloud-init sposta `ponte/` in
`/root/ponte` (le credenziali escono dalla partizione FAT, che chiunque abbia la
SD può leggere), lancia `setup.sh` e riavvia. Il log resta in `/var/log/ponte-setup.log`.

### 2b. Su un Raspberry Pi OS già installato

```bash
scp ponte.conf setup.sh portale-login ponte-schermo ponte-guardia ponte-reti wifi-ap.sh ponte-ap tft35a.dtbo pi@raspberrypi.local:~/ponte/
ssh pi@raspberrypi.local 'sudo bash ~/ponte/setup.sh && sudo poweroff'
```

### 3. Accensione

> **Il primo avvio va fatto già sul posto, o col cavo di rete staccato.** Da quel
> momento il Pi fa da server DHCP su eth0: collegato al router di casa, distribuirebbe
> indirizzi sulla tua rete.

Collega eth0 allo switch e accendi. Al primo avvio servono 2-3 minuti, riavvio
compreso. Poi i dispositivi sullo switch ricevono un indirizzo 10.42.0.x.

### 4. SD in sola lettura (quando tutto funziona)

```bash
sudo raspi-config nonint do_overlayfs 0 && sudo reboot   # attiva
sudo raspi-config nonint do_overlayfs 1 && sudo reboot   # disattiva, per modificare qualcosa
```

Con l'overlay attivo ogni modifica si perde al riavvio: prima di cambiare qualcosa,
disattivalo e riavvia.

## VPN

Con `VPN_CHIAVE_PRIVATA` compilata in `ponte.conf`, `setup.sh` crea la connessione
NetworkManager `wg-ponte`. NetworkManager ha WireGuard di serie, quindi
`wireguard-tools` non serve. Il Pi chiama il server: dal WiFi non deve entrare niente,
e il keepalive a 25 s tiene aperto il NAT della rete.

- Nel tunnel passano solo `VPN_RETI`, non tutto il traffico: internet resta sul WiFi,
  e un altro router dietro al ponte con una sua VPN (per esempio verso lo stesso
  server) esce dal NAT come prima, senza finire dentro questo tunnel.
- Sul server, il peer del Pi va con `AllowedIPs = <VPN_INDIRIZZO>, 10.42.0.0/24` e una
  rotta verso 10.42.0.0/24; sul client da cui ti colleghi aggiungi 10.42.0.0/24 agli
  `AllowedIPs`. Le reti non devono sovrapporsi: 10.42.0.0/24 non va usata altrove nella VPN.
- La tabella `nm-shared-eth0` che NetworkManager crea per lo switch rifiuta le
  connessioni nuove che non nascono dallo switch. Lo script
  `/etc/NetworkManager/dispatcher.d/91-ponte-vpn` ci aggiunge
  `iifname wg-ponte oifname eth0 accept` a ogni attivazione, perché NM ricrea la
  tabella ogni volta.
- `VPN_CONTROLLI` (`nome=indirizzo ...`) elenca gli indirizzi che lo schermino prova
  ogni 30 s, sulla riga VPN.

Per aggiungerla o cambiarla su un ponte già installato con la SD in sola lettura,
senza disattivare l'overlay e senza riavvio, c'è `strumenti/installa-a-caldo.sh`:
copia sul Pi, in una cartella, lo script, `ponte.conf`, `ponte-schermo`,
`ponte-guardia`, `portale-login`, `ponte-reti`, `wifi-ap.sh`, `ponte-ap` e `setup.sh`, poi
`sudo systemd-run --unit installa-a-caldo bash installa-a-caldo.sh <cartella>`
(meglio ancora da un PC collegato allo switch, dove la SSH non cade quando il WiFi
si ricollega). Scrive sia in `/` sia sotto `/media/root-ro` e alla fine cancella la
copia di `ponte.conf`. Per ultime sistema le schede WiFi (`wifi-ap.sh --subito`): se
il ponte non torna online riavvia prima di toccare la SD, e riparte com'era.

Prima di lanciarlo, dal PC: `bash strumenti/controlla-prima-del-deploy.sh` (o `--solo-file` senza rete). Controlla i file e la
sintassi, poi prova ping e SSH al ponte (`pi@10.42.0.1`, o l'indirizzo dato come argomento). Con il ponte offline (banco spento) esce
con codice 2 e dice di rimandare: il deploy a caldo si fa solo a banco acceso, con il ponte raggiungibile, e si segue con
`journalctl -fu installa-a-caldo`.

## Access point con una chiavetta

Il chip WiFi del Pi 3 sa fare da access point, ma non insieme al client su un altro
canale; molte chiavette USB economiche (per esempio la TP-Link TL-WN722N v2/v3,
RTL8188EUS, driver `rtl8xxxu`) fanno solo il client. Quindi i ruoli si scambiano:
la chiavetta si collega alla rete WiFi e il chip interno fa l'access point.

In `ponte.conf`: `WIFI_USB_MAC` (il MAC della chiavetta, `cat /sys/class/net/wlan1/address`),
`AP_SSID`, `AP_PSK`, `AP_CANALE`, `AP_IP`. Serve il pacchetto `hostapd` (lo installa
`setup.sh`; su un ponte con la SD in sola lettura va prima tolto l'overlay). `wifi-ap.sh` allora:

- dà alle schede nomi fissi con due file `.link` per MAC permanente: `wlwan` la
  chiavetta, `wlap` il chip interno, qualunque sia l'ordine in cui compaiono all'avvio;
- fa presentare la chiavetta alla rete col **MAC del chip interno** (o `MAC_CLONATO`):
  il portale riconosce il Pi già registrato, senza un login nuovo e senza contare un
  dispositivo in più;
- toglie `wlap` a NetworkManager e scrive `/etc/ponte/hostapd.conf` (WPA2, solo
  `WPA-PSK`, `wmm_enabled=1`); l'AP ha un MAC suo, ricavato da quello del chip;
- attiva `ponte-ap.service`, che dà a `wlap` l'indirizzo `AP_IP`, fa il NAT verso la
  chiavetta, lancia un dnsmasq solo per il WiFi e poi hostapd. La tabella nftables
  `ponte-ap` chiude al WiFi la VPN e lascia entrare nel WiFi solo le risposte, come per
  lo switch; il dispatcher `92-ponte-ap` lo fa entrare nello switch;
- scrive `/etc/ponte/rete.conf`, da cui guardia, schermo e login leggono la scheda client.

Perché non NetworkManager, che pure sa fare l'AP: NetworkManager 1.52 passa a
wpa_supplicant `WPA-PSK WPA-PSK-SHA256` anche col PMF spento. Il firmware del BCM43430
trasmette un beacon suo con il solo PSK, mentre il messaggio 3/4 dell'handshake elenca
tutti e due: Android 15 vede la differenza e si stacca subito dopo il 3/4, mostrando la
rete come "salvata" e non "password errata". Con il PMF acceso, invece, il chip rifiuta
proprio le chiavi ("key setting validation failed").

Lo schermino conta insieme dispositivi via cavo e sul WiFi (`Connessi 4 dispositivi
(cavo 3, WiFi 1)`), e mostra "AP down" in rosso sulla riga LAN. La guardia sorveglia
solo la scheda client: se si pianta l'AP, `ponte-ap.service` riparte da solo.

Due cose imparate a spese del ponte, che `wifi-ap.sh --subito` evita:

- mai `unbind`/`bind` della chiavetta mentre è collegata: ha bloccato il kernel
  (risponde al ping, la SSH non arriva al banner, e il watchdog non scatta);
- dopo aver rinominato le schede, wpa_supplicant le cerca col nome vecchio ("Could not
  connect to kernel driver"): vanno riavviati lui e NetworkManager.

## Più reti WiFi

`setup.sh` crea la rete principale (`ponte-wifi`, priorità 100, con il login sul portale).
Si possono salvare altre reti: l'hotspot di un telefono, un'altra rete di casa. Sono profili
NetworkManager `ponte-wifi-*`, priorità sotto 100, senza captive portal (il login e il
dispatcher valgono solo per `ponte-wifi`: sulle altre non parte).

`ponte-reti` (servizio `ponte-reti.service`) cambia rete da solo:

- se la rete in uso resta **30 s senza internet** (o il WiFi non è collegato) e un'altra rete
  nota è **visibile** (scan con `nmcli dev wifi list --rescan yes`), passa a quella e **ci resta
  finché funziona**. Non c'è un ritorno periodico alla principale;
- quando anche quella resta senza internet, o sparisce, prova la successiva tra le note
  visibili, a rotazione (dalla più alta per priorità, poi si riparte da capo; con due sole reti si torna alla principale);
- **segnale debole**: se il segnale della rete in uso resta sotto `SEGNALE_MIN` (% di nmcli:
  60 = circa -70 dBm, 50 = -75, 30 = -85; default 60: la guardia ha visto il gateway muto con segnali fra -67 e -75 dBm) per `SEGNALE_DOPO` (20 s) e un altro
  access point noto visibile è sopra la soglia e almeno `SEGNALE_MARGINE` (15) punti meglio,
  passa a quello. Vale anche per un altro access point della **stessa** rete (il Pi non fa
  roaming da solo: una rete con più access point, come uno studentato, lo tiene attaccato a
  uno lontano finché cade). Con un solo access point visibile non cambia niente; fra due
  ricerche per segnale passa almeno un minuto, e dopo il cambio resta lì finché il segnale è
  buono e c'è internet. Il segnale è misurato con `iw dev <scheda> link` (dBm) o
  `nmcli -f IN-USE,SIGNAL`;
- sulla principale, prima di cambiare, parte un login sul portale (a 10 s);
- niente cicli frenetici: un cambio alla volta, almeno 10 s fra due tentativi, e se nessuna rete
  ha internet continua a ruotare ogni 30 s con un solo messaggio di log ogni 5 minuti;
- dopo ogni cambio riparte la VPN `wg-ponte`; NAT e DHCP sullo switch e sull'AP non cambiano
  (restano agganciati alla scheda client, non alla rete);
- il log è nel journal (`journalctl -t ponte-reti`) e, al massimo ogni mezz'ora, in
  `/var/log/ponte-guardia.log` sulla SD vera.

`ponte-guardia` ricollega la rete **in uso** (anche una di riserva), non sempre la principale.
Le soglie si cambiano con `/etc/ponte/reti.conf` (`SENZA_INTERNET_DOPO`, `PAUSA`, ...).

Hotspot del telefono: il Pi 3B vede solo i **2,4 GHz**. Su Android il punto di accesso deve
essere a 2,4 GHz (Impostazioni > Hotspot > Banda); su iPhone attiva "Massima compatibilità".
Il telefono deve essere visibile (non nascosto), con WPA2 (o WPA2/WPA3 misto). Attenzione ai
dati mobili: se il Pi passa all'hotspot, tutto quello che c'è dietro lo switch consuma i
dati del telefono.

### Aggiungere una rete

Con una nuova installazione, in `ponte.conf` (`WIFI2_SSID`, `WIFI2_PSK`, `WIFI2_PRIORITA`,
fino a `WIFI9_`). Su un ponte già in funzione, anche con la SD in sola lettura:

```bash
scp strumenti/aggiungi-rete.sh pi@10.42.0.1:/tmp/       # da un PC sullo switch
ssh pi@10.42.0.1
sudo bash /tmp/aggiungi-rete.sh "Nome della rete" - 50  # '-' = la password si digita, non resta nella history
nmcli -t -f NAME,TYPE con show | grep wifi                # ponte-wifi e ponte-wifi-<nome>
```

Lo script crea il profilo sulla scheda client (`/etc/ponte/rete.conf`), lo scrive anche
sulla SD vera (`mount -o remount,rw /media/root-ro`, copia da `/run`, `sync`, di nuovo in sola
lettura) e, se il Pi non è collegato, si collega subito. Non stampa la password. Per reti
nascoste `NASCOSTA=1`, per collegarsi subito anche da online `ATTIVA=1`. Si toglie con
`sudo nmcli con delete id ponte-wifi-<nome>` (e, con l'overlay, rimuovendo il file in
`/media/root-ro/etc/NetworkManager/system-connections/` dopo un remount rw).

Su un ponte installato, `ponte-reti` arriva con `strumenti/installa-a-caldo.sh`
(copia anche `ponte-reti` nella cartella). Se il `ponte-guardia` sul Pi ha modifiche locali
(per esempio il controllo di OctoPrint) lo script si ferma: vanno riportate nel repo prima.
`bash strumenti/prova-reti.sh` prova la logica di scelta con `nmcli` finto.

## Comandi utili

Via SSH a `10.42.0.1`, da un PC collegato allo switch:

```bash
nmcli con show --active                 # ponte-wifi, ponte-lan e wg-ponte attive?
cat /run/ponte-schermo-vpn/*            # ultimo esito dei controlli VPN
journalctl -t portale-login             # esito dei login
journalctl -t ponte-guardia             # guasti del WiFi e riparazioni
cat /var/log/ponte-guardia.log          # log salvati prima dei riavvii della guardia
sudo /usr/local/sbin/portale-login      # forza un tentativo adesso
ls /run/portale-login/                  # pagine del portale dell'ultimo tentativo (p0..p5.html)
sudo cat /dev/fb0 > schermo.raw         # "foto" dello schermino (RGB565, 480x320)
```

## Alternative al login automatico

- **A mano**: da un PC sullo switch apri `http://neverssl.com`: il portale autentica
  il Pi, quindi tutta la LAN.
- **MAC clonato**: in `MAC_CLONATO` metti il MAC di un dispositivo già registrato.
  Sul telefono va preso il MAC *privato* che usa per quella rete, non quello
  hardware. Quel dispositivo poi non deve più collegarsi alla rete, perché due MAC
  uguali si buttano fuori a vicenda.

## Licenza

Uso non commerciale, licenza [PolyForm Noncommercial 1.0.0](LICENSE): vietato venderlo o usarlo in prodotti commerciali senza permesso scritto dell'autore (prima del 18 dicembre 2026 era MIT). L'overlay `tft35a.dtbo` è di [goodtft/LCD-show](https://github.com/goodtft/LCD-show)
e non è incluso.
