# Adaptateur USB-CAN ManoMano (志明电子 USB-CAN-V6.0) : protocole série V4.0

Vérifié en boucle interne le 2026-11-03 (adaptateur seul, mode boucle + silencieux, rien sur un bus). Émission sur un vrai bus pas encore testée (banc vLinker + Rigol à faire). Contexte, achat, recherches : `docs/notes-2026-10.md`. Pages de doc : `docs/vendor/zm-protocole-v6/`.

Source de la doc : « USB-CAN 转换器通信协议 V4.0 2019.10.29 », aperçu public `https://wenku.csdn.net/doc/86k5vf4xhb` (sections 0x01-0x03 seulement), fichier `USB_CAN通信协议 V4.0_2019.10.29.docx` du pack Baidu 2019 `https://pan.baidu.com/s/1Qnecft9ewQlAp1WOgTbXhA` (code `mssf`, `USB_CAN/通信协议(用于二次开发)/`). La doc V6 (pack « 按键版 », trames `55 AA … 5A`) ne s'applique PAS : aucune réponse testée.

## Trame

- `/dev/ttyUSB0` (CH340), 460800 8N1. 30 octets fixes, inutilisés à 0.
- Hôte → adaptateur : `55 AA <fn> …`. Adaptateur → hôte : `AA 55 <type> …`.
- b28 = sum(b0..b27) & 0xFF (en-tête compris), b29 = `88`.

## Hôte → adaptateur

- `01` réglages : b3 mode (00 normal, 01 boucle, 02 silencieux, 03 boucle + silencieux), b4 tBS1, b5 tBS2, b6 BRP haut, b7 BRP bas, b8 réémission auto (0 oui, 1 non), b9..b11 `77 88 99` (repris de la doc, rôle inconnu, variante sans non testée).
  Débit = 36 MHz / ((BRP+1)(tBS1+tBS2+3)). 500k : `55 aa 01 00 0d 02 00 03 00 77 88 99 00…00 aa 88` (tBS1 13, tBS2 2, BRP 3, échantillonnage 83 %).
- `02` filtre : b3 n° (0-13), b4 on/off, b5..b8 ID, b9..b12 MASK (32 bits, poids fort d'abord). Au démarrage le filtre 0 laisse tout passer.
- `03` émission : registres bxCAN du STM32, poids fort d'abord : b3..b6 TIR, b7..b10 TDTR, b11..b14 TDHR, b15..b18 TDLR.
  - TIR = StdId<<21 (ou ExtId<<3) | IDE<<2 | RTR<<1 | TXRQ (bit 0, mis à 1 dans nos essais).
  - TDTR = DLC (bits 3..0).
  - TDLR = d0 | d1<<8 | d2<<16 | d3<<24, TDHR = d4 … d7 : sur le fil b11..b18 = d7 d6 … d0.
- `04` reset logiciel, `05` remise à zéro des compteurs : cités par la doc, format non vu.

## Adaptateur → hôte

- `01` statut (~2 Hz) : b10..b12 débit (gros-boutiste), b25 mode, b16 et b20 s'incrémentent de 1 par trame émise (émissions / succès probables), b26 = 01 (inconnu).
- `02` (~2 Hz) : b3..b6 compteur qui croît sur la voiture, b7..b8 `46 D1` (inconnu).
- `03` trame reçue : b3..b6 RIR (StdId = RIR>>21, ExtId = RIR>>3, IDE = bit 2, RTR = bit 1), b7..b10 RDTR (DLC = b10 & 0x0F), b11..b18 = d7 … d0, b19..b22 compteur de trames reçues.
  - **Les octets au-delà du DLC et ceux d'une trame RTR sont des restes de la boîte aux lettres** (vu : DLC 0 → `db 89 8a …`, RTR → données de la trame précédente) : ne garder que les DLC premiers octets.

## Essais

- `bench/usbcan_v4_loopback.py` : premier essai (variantes de somme, 0x01, retour à 500k).
- `bench/usbcan_v4_loopback_variants.py` : std 123/7FF/000, RTR, étendues 18DAF110 / 1FFFFFFF / RTR, DLC 0..8, toutes revenues à l'identique. Log `logs/20261103-*-usbcan-v4-loopback-variants.log`.
- Après chaque essai l'adaptateur est remis en mode normal 500k (statut relu).

## Passerelle SocketCAN : `usbcan_bridge.py`

Tests : `.venv/bin/python -m pytest tests/test_usbcan_bridge.py` (22, trames réelles du banc).

```
sudo modprobe vcan
sudo ip link add dev usbcan0 type vcan
sudo ip link set up usbcan0
.venv/bin/python usbcan_bridge.py --iface usbcan0                      # écoute seule : mode silencieux, ni émission ni ACK
.venv/bin/python usbcan_bridge.py --iface usbcan0 --allow-tx 601,7E0  # mode normal, n'émet que ces IDs (8 chiffres = étendu)
.venv/bin/python usbcan_bridge.py --iface usbcan0 --loopback --allow-tx 123  # banc : boucle + silencieux, rien ne sort
```

- Les trames envoyées sur `usbcan0` par d'autres programmes (`cansend`, python-can, `~/projects/diag/canm/can_session.py`) partent sur le bus seulement si leur ID est dans `--allow-tx`, sinon `tx refused` sur stderr. Liste vide = mode silencieux (l'adaptateur n'acquitte même plus).
- À l'arrêt (Ctrl-C, SIGTERM), l'adaptateur est remis en mode silencieux.
- **Écart de 2 ms imposé entre deux commandes série** : sans lui, environ 1 trame sur 3 perdue quand elles se suivent à ~1 ms (std puis étendue). Avec : 100/100 au banc (log `logs/20261103-121314-usbcan-bridge-loopback-paced.*`). Plafond ~500 trames/s en émission.
- Vérifié en boucle interne le 2026-11-03 : std, étendues, RTR (DLC conservé), DLC 0..8, rafales. Pas encore sur un vrai bus.
- Débits autres que 500k : calculés par la formule, non vérifiés.
