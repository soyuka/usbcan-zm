# capture.bin : observations reproductibles

Exécution : `python3 analyze_capture.py > analysis_capture.json`. Les offsets et index de paquets commencent à zéro ; les bornes indiquées sont inclusives. Le script lit seulement la capture. Les statistiques complètes sont dans [analysis_capture.json](analysis_capture.json).

## Faits vérifiés dans la capture

- 19 950 octets constituent 665 paquets complets de 30 octets, sans reste ni erreur de cadrage : début `AA 55`, fin `88`. L'octet 2 distingue les types 1/2/3 : 39/39/587 paquets. Découpage : [analyze_capture.py:75](analyze_capture.py#L75).
- Les 39 paquets de type 1 sont identiques. Le type 2 varie seulement aux offsets 5, 6, 28 ; le type 3 aux offsets 3, 4, 17, 18, 21, 22, 28. Le JSON contient toutes les valeurs constantes et tous les domaines variables par type. Calcul : [analyze_capture.py:89](analyze_capture.py#L89).
- Les octets 3–6 du type 3 portent un encodage compact observé : lire ces quatre octets en big endian puis décaler de 21 bits vers la droite, soit `(b3 << 3) | (b4 >> 5)`, donne les identifiants `601` à `60E` (hex), chacun 39 fois, et `681`, 41 fois. Cette observation ne démontre pas la signification des bits de format étendu ou RTR. Les valeurs brutes et les deux ordres d'octets sont conservés dans le JSON : [analyze_capture.py:94](analyze_capture.py#L94).
- `(sum(bytes[0:28]) - byte[28]) mod 256` vaut 0 pour 325 paquets, 1 pour 332, 2 pour 8. Les 78 paquets des types 1/2 correspondent tous à la somme additive ; pour le type 3, les effectifs sont 247/332/8. Formule : [analyze_capture.py:138](analyze_capture.py#L138).
- Le XOR des octets 0–27 correspond à l'octet 28 dans 0/665 cas. Aucun candidat CRC-8 parmi les 1 020 configurations testées : polynômes 1–255, calcul MSB/LSB, sortie avec/sans inversion des bits. Résultat identique pour les 587 paquets de type 3 pris seuls : aucun candidat. Pour une longueur fixe de 28 octets, toute initialisation fixe et tout XOR final fixe ajoutent une constante ; le test vérifie donc si `CRC(init=0) XOR byte[28]` reste constant. Cela exclut ces constructions CRC-8 sur ces octets exacts, avec toute initialisation/XOR final fixes. D'autres plages d'octets, champs modifiés, états cachés ou algorithmes restent possibles. Calculs : [analyze_capture.py:13](analyze_capture.py#L13), [analyze_capture.py:27](analyze_capture.py#L27), [analyze_capture.py:140](analyze_capture.py#L140).
- Aux offsets internes 2–28 : 2 occurrences de `AA`, 9 de `55`, 2 de `88`, aucune de `AA 55`. Calcul : [analyze_capture.py:143](analyze_capture.py#L143).
- Les octets 19–22 du type 3, interprétés en big endian, vont de 4363 à 4949. Écarts successifs : 0:169, 1:270, 2:134, 3:4, 4:9 ; aucune diminution. L'octet bas reboucle aux paquets 276 et 566. Le champ 3–6 du type 2 va de 4377 à 4948 ; son écart avec la dernière valeur du type 3 qui le précède vaut 0:27, 1:11, 2:1. Progression : [analyze_capture.py:58](analyze_capture.py#L58).
- Aucun préfixe identique de 28 octets n'apparaît avec deux valeurs différentes à l'octet 28. La capture ne fournit donc pas ce contre-exemple à une fonction déterministe de ces 28 octets. Vérification : [analyze_capture.py:156](analyze_capture.py#L156).

- Pour le rang `i` parmi les paquets de type 3, `C-(4363+i)` est toujours positif ou nul : distribution 0:106, 1:93, 2:124, 3:149, 4:74, 5:40, 6:1 ; la dernière valeur est nulle. Après ajustement `C-k`, cet écart reste positif ou nul (0:160, 1:127, 2:142, 3:107, 4:45, 5:6). Formule enregistrée dans les progressions : [analyze_capture.py:70](analyze_capture.py#L70).

## Disposition observée des octets

| Type | Champs observés |
| --- | --- |
| Commun | 0–1 : `AA 55` ; 2 : type ; 28 : octet de contrôle ; 29 : `88` |
| 1 | 3 : `01` ; 4–9 : zéro ; 10–12 : `07 A1 20` ; 13–27 : zéro |
| 2 | 3–6 : compteur candidat ; 7–8 : `46 D1` ; 9–27 : zéro |
| 3 | 3–6 : champ compact ci-dessus ; 7–9 : zéro ; 10 : `08` ; 11–18 : huit octets de données candidats ; 19–22 : compteur candidat ; 23–27 : zéro |

Ces dispositions reprennent les domaines d'octets constants et variables calculés dans [analyze_capture.py:89](analyze_capture.py#L89). Les noms de champs restent des interprétations, hormis leurs positions et valeurs observées.

## Hypothèse et limites

Le champ 19–22 du type 3 ressemble à un compteur de réception. Sa corrélation avec le type 2 et ses répétitions consécutives soutiennent cette lecture, sans prouver sa signification ni sa relation avec le temps physique. Un compteur global de réceptions échantillonné pendant le vidage d'une FIFO est compatible avec les valeurs observées en avance sur le rang de chaque trame ; cette architecture reste une hypothèse.

Pour chacun des 587 paquets de type 3, remplacer l'entier `C` de ce champ par `(C-k) mod 2^32`, puis sommer les octets 0–27 modulo 256, reproduit l'octet 28 pour un unique `k` parmi `{0,1,2}`. Effectifs : k=0:247, k=1:332, k=2:8. Aucun échec ni cas ambigu ; aucun ajustement retenu ne franchit une frontière d'octet. Vérification : [analyze_capture.py:105](analyze_capture.py#L105).

Il s'agit d'un ajustement a posteriori : `k` est choisi grâce à l'octet de contrôle observé et n'est pas connu indépendamment. **Ce n'est pas une règle de checksum prédictive**, ni la preuve qu'un compteur change après le calcul du checksum. La capture n'exerce aucune retenue d'octet dans cet ajustement ; un test synthétique 255→256 vérifie que le script remplace correctement l'entier complet.

## Validation et intégrité

Les tests ciblés ont précédé les implémentations ; leurs échecs attendus pour module/fonction absents ont été observés. Les deux commandes passent :

- `python3 -m unittest test_analyze_capture.AnalyzeCaptureTest.test_capture_and_counter_carry`
- `python3 -m unittest test_analyze_capture.AnalyzeCaptureTest.test_crc8_known_samples`

Sur `123456789`, les exemples CRC donnent `F4` pour le polynôme MSB `07` et `A1` pour le polynôme LSB `8C`, avec initialisation nulle et sans XOR final. Tests : [test_analyze_capture.py:8](test_analyze_capture.py#L8).

SHA256 avant/après identique : `10a9791e7497fbf15d7bd5e52b7823ab338e3ac434f060c04892d027274c855e`. Calcul : [analyze_capture.py:168](analyze_capture.py#L168).
