# Banc : apprendre à émettre avec l'adaptateur USB-CAN (CH340, `AA 55 … 88`)

But : trouver le format d'émission de l'adaptateur sans toucher à la voiture. Le vLinker (ELM327, connu et fiable) sert de référence à 500k, le Rigol de juge électrique.

## Matériel

- Adaptateur USB-CAN (port `/dev/serial/by-id/usb-1a86_USB_Serial-if00-port0`, 460800 baud).
- vLinker FS (`/dev/ttyUSB*` FTDI 0403:6015, 115200 baud).
- Rigol DHO804 + 2 sondes.
- Une terminaison entre H et L : 120 Ω, ou n'importe quoi entre 100 et 150 Ω, ou 2 × 240 Ω en parallèle. À défaut, un câble Dupont femelle-femelle sur le cavalier `RES` de l'adaptateur (= sa 120 Ω interne). Une seule terminaison suffit sur un banc de quelques dizaines de cm.
- Alimentation 12 V pour le vLinker s'il en a besoin (voir étape 1).

## Câblage simple (sans terminaison, choisi le 2026-10-29)

```
  vLinker (fiche OBD mâle)        adaptateur USB-CAN (bornier vert)
  ┌──────────────────┐
  │ 6  CAN H  ●──────┼──────────► CANH
  │ 14 CAN L  ●──────┼──────────► CANL
  │ 4  masse  ●──────┼──────────► GND
  │ 16 +12 V  ●  (rien, sauf si le vLinker ne répond pas en USB seul)
  └──────────────────┘
  Rigol : CH1 pince sur H, CH2 sur L, masses des sondes sur GND
```

Pas de résistance : sur 30 cm à 500k ça passe souvent. Si le Rigol montre des fronts qui sonnent ou si les trames ne passent pas, ajouter 100-150 Ω entre H et L.

## Câblage complet

```
  vLinker (fiche OBD mâle)            adaptateur USB-CAN
  broche 6  (CAN H)  ───────────────  CANH
  broche 14 (CAN L)  ───────────────  CANL
  broche 4/5 (masse) ───────────────  GND
  broche 16 (+12 V)  ── + alim 12 V (si nécessaire)
  broche 4/5         ── - alim 12 V

  120 Ω entre CANH et CANL (ou cavalier RES)
  Rigol : CH1 sur H, CH2 sur L, masses des sondes sur GND
```

Brancher la fiche OBD : pics/Dupont dans les alvéoles 6, 14, 4, 16 de la fiche mâle du vLinker. Rien d'autre.

## Étapes

1. **vLinker vivant** : seul sur USB, `ATZ` puis `ATRV`. S'il ne répond pas, ou `ATRV` ~0 V et `CAN ERROR` plus loin : il faut le 12 V sur 16/4.
2. **Repos électrique** (Rigol, rien n'émet) : H et L ≈ 2.5 V chacune. Sinon câblage.
3. **Sens connu → adaptateur** (valide notre décodage RX et la somme de contrôle sur un contenu choisi) :
   - adaptateur en lecture brute (460800) ;
   - vLinker `AT SP 6`, `AT CAF0`, `AT SH 123`, puis envoyer `11 22 33 44 55 66 77 88`, puis `AT SH 7FF` + `01`, etc.
   - attendu : paquets type 03 avec ID 123 / 7FF et nos données ; Rigol décodage CAN 500k confirme la trame et l'ACK.
   - si le vLinker répond `CAN ERROR` / `NO DATA` sans ACK : l'adaptateur est en écoute seule (pas d'ACK) ou à un autre débit.
4. **Adaptateur → vLinker** (le vrai test) :
   - vLinker en écoute `AT MA` (moniteur tout ID), Rigol en décodage CAN 500k, déclenchement sur début de trame ;
   - envoyer à l'adaptateur des paquets candidats (format miroir du type 03 avec ID 123, données connues, variantes de somme de contrôle / type), un par un, en notant ce que voient vLinker et Rigol ;
   - le premier candidat qui fait apparaître `123 11 22 …` sur le vLinker donne le format d'émission.
5. **Config** : une fois l'émission comprise, chercher le réglage du débit (type 01 contient `07 A1 20` = 500000) et du mode écoute seule, même méthode.

## Règles

- Banc uniquement, jamais sur la voiture tant que l'émission n'est pas comprise et rejouée sans surprise.
- Pas de broadcast `7DF`, pas d'ID diag réel de la voiture pendant les essais : IDs `123` / `7FF` seulement.
- Tout est loggé dans `logs/` (TX/RX bruts des deux adaptateurs).
