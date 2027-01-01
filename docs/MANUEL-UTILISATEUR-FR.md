# LeapMotor Mate — Manuel utilisateur

> **Version de Mate :** v5.16.2 · **Langue :** Français

## Nouveautés de la version 5.16.2

- **Aperçu** (#564, @maxtkirk) : pendant la recharge d'une T03, son image montre la trappe de recharge ouverte avec le pistolet branché, comme l'application officielle. Avant, le câble était dessiné et la trappe restait fermée.

### Nouveautés de la version 5.16.1

- **Recharges** (#563, @arekm) : après une modification, la ligne montre tout de suite les nouveaux kWh. Avant, une recharge à domicile passée à un type public, ou une recharge fusionnée après la saisie des kWh de la borne, gardait les anciens jusqu'à ce que le jour soit rouvert. La case du prix suit aussi le coût.
- **Statistiques** (#563) : une recharge fusionnée compte une seule fois, comme dans Recharges. Avant, elle comptait une fois par morceau.
- **Wallbox** (#563) : **Dernière recharge à domicile** montre le coût de la recharge entière. Avant, pour une recharge fusionnée, c'était celui de son dernier morceau.
- **Rapports** (#563) : le nombre au-dessus de la carte, **Trajets du mois**, est le même que dans *Trajets totaux*. Avant, c'était le nombre de lignes dessinées sur la carte.
- **Décimales** (#563) : Aperçu, Santé de la batterie, Recharges et Paramètres les écrivent dans la langue de l'interface : 96,1 et non 96.1.

### Nouveautés de la version 5.16.0

- **Thème** (#562, @m4rt0s) : les trois boutons en bas du menu choisissent *Clair*, *Sombre* ou *Comme l'appareil*. Mate démarre toujours en sombre. Une page avec des graphiques se recharge pour les dessiner dans les nouvelles couleurs, et attend si vous avez saisi quelque chose sans l'envoyer.
- **Menu** (#562, @m4rt0s) : d'abord les pages les plus ouvertes (Aperçu, Trajets, Recharges, Statistiques, Commandes, Véhicule), puis les autres sous *Activité*, *Analyse* et *Voiture*. Sur un écran large, le bouton à côté du thème réduit le menu à ses icônes ; sur téléphone, le bouton du menu est maintenant à gauche. Les adresses des pages sont les mêmes.
- **Couleurs** : les gris du thème sombre sont neutres, ils étaient bleus, et les tuiles de Trajets et de *Statistiques → Mois* n'ont plus de dégradé coloré.

### Nouveautés de la version 5.15.3

- **Recharges → ✎** (#560, @m4rt0s) : **OK** ou Entrée sans modifier le chiffre ferme la case. Avant, l'estimation était enregistrée comme le total payé, et la recharge ne suivait plus son type, le tarif ou les kWh saisis ensuite. Une recharge à qui c'est arrivé porte encore **facturé** : Mate ne peut pas la distinguer d'un prix réellement payé, et *Réinitialiser*, dans le ✎, ramène la valeur calculée. Une estimation qui est bien ce que vous avez payé se saisit dans la ligne **✎ Manuel** du menu du type.
- **Recharges** : une recharge fusionnée montre son coût entier dès que vous changez son type, son prix, son lieu ou ses kWh. Avant, la ligne ne montrait que le premier morceau jusqu'à ce que le jour soit rouvert ; les coûts enregistrés étaient justes.
- **Aperçu** (#561, @m4rt0s) : porte avant gauche ouverte, l'image de la voiture la dessine devant la porte arrière.

### Nouveautés de la version 5.15.2

- **Paramètres → Sauvegarde automatique** (#555, @ikorpershoek) : une sauvegarde vers un NAS en SMB va maintenant jusqu'au bout. Avant, elle pouvait laisser dans le dossier un fichier `.tmp.db` vide et ne jamais finir, sans aucun message. Mate prépare la copie à côté de sa base et ne place dans le dossier que le fichier terminé. La sauvegarde quotidienne ne bloque plus la lecture de la voiture quand le dossier est lent ou ne répond pas ; après une heure sans réponse, la carte le dit. Les fichiers `.tmp.db` vides déjà présents peuvent être supprimés.
- **V2L** : le bloc de l'Aperçu montre deux chiffres, **De la batterie**, qui est mesuré, et **Vers l'appareil, estimation**. Le chiffre unique d'avant pouvait être bien trop élevé si la voiture dormait avant la session : avec un compteur qui a mesuré 45 Wh, il disait 101. *Statistiques → Total V2L* est maintenant ce qui est sorti de la batterie, avec l'estimation en dessous, et les sessions passées sont recalculées. Dans Home Assistant, il y a un nouveau capteur, **`V2L Battery Energy`** ; `V2L Power` et `V2L Session Energy` sont l'estimation, ils peuvent donc être plus bas qu'avant.

### Nouveautés de la version 5.15.1

- **Recharges** (#558) : supprimer une recharge fusionnée en supprime tous les morceaux, comme pour les trajets. Avant, seul le premier partait : les autres n'étaient sur aucune page, mais les Statistiques les comptaient. Mate fusionne de lui-même une recharge qu'une pause a coupée en deux, cela pouvait donc arriver sans rien fusionner. Les morceaux déjà restés reviennent dans la page des recharges comme des recharges à part, où vous pouvez les regarder et les supprimer.
- **Prix de recharge** (#559) : une recharge à la maison dont le prix vient d'un capteur Home Assistant ne reste plus sans coût. Avec *Toujours à la maison*, Mate ne cherchait qu'un prix fixe et ignorait le capteur, ainsi que les plages horaires : les deux comptent maintenant, et les recharges restées sans coût sont tarifées aussi loin que va l'historique du capteur. Le coût est calculé quelques minutes après la fin de la recharge, sans attendre que Mate soit ouvert, et si Home Assistant ne répond pas, Mate redemande. S'il n'y a pas de prix de secours, la page le dit et montre le champ.

### Nouveautés de la version 5.15.0

- **Préparer le véhicule → Préparations programmées** (#556) : une programmation écrite par l'application officielle sous Android n'empêche plus Mate d'enregistrer ou de supprimer les autres. Avant, la page répondait *unsupported payload fields* ou *preparation items must be explicitly enabled*. Un élément désactivé dans l'application n'apparaît plus comme activé, et *Modifier* ne le coche plus. Quand la liste ne peut pas être lue sur le cloud Leapmotor, la page le dit et n'envoie rien : avant, un enregistrement ne laissait sur la voiture que la nouvelle programmation, et une suppression les retirait toutes.
- **Graphiques** (#557, @arekm) : chaque courbe a son nom au-dessus de sa bande, dans sa couleur et du côté de son échelle : Trajets, Recharges, Wallbox, *Véhicule → Pression des pneus par jour* et *Statistiques → Graphiques*, où les bandes d'événements ont aussi un nom. Le nom affiche et masque la courbe, comme le faisait la légende, et les choix déjà faits dans le navigateur restent. *Statistiques → Consommation* nomme ses séries de la même façon. Après une mise à jour, le navigateur charge de lui-même les nouveaux scripts ; une page restée ouverte pendant la mise à jour montre les noms une fois rechargée.
- **Paramètres → Sauvegarde automatique** : dans l'add-on Home Assistant, le dossier peut se trouver dans `/share`, donc les copies peuvent aller sur un NAS ajouté à Home Assistant comme stockage réseau avec l'usage *Share*. Dans l'add-on et sous Docker, un dossier qui n'est pas sur un volume monté est refusé : la sauvegarde était annoncée réussie et se perdait quand le conteneur était recréé. Si vous en aviez enregistré un, la prochaine sauvegarde échoue et la carte dit pourquoi.

### Nouveautés de la version 5.14.0

- **Trajets : vent et météo** (#554, @moknik) : la page d'un trajet montre la météo du trajet, le vent avec ses rafales, et la part qui soufflait de face ou de l'arrière le long du parcours. Les données viennent d'Open-Meteo, aussi pour les trajets déjà enregistrés : Mate les complète de lui-même, jusqu'à douze toutes les cinq minutes. Il utilise la même trace GPS que le dénivelé, donc il ne fonctionne que si cet interrupteur est activé ; *Paramètres → Valeurs par défaut des trajets → Vent et météo du trajet* désactive la météo seule.
- **Paramètres → Sauvegarde automatique** (#555, @moknik) : un dossier qui n'est pas un chemin complet (`\\nas\partage` sous Linux, `smb://…`, un simple nom) reçoit un message qui dit quoi saisir, au lieu d'être refusé comme étant dans l'installation de Mate. `//nas/partage` est désormais refusé hors de Windows : il était pris pour un dossier local, si bien que dans Docker et dans l'add-on la sauvegarde était annoncée réussie et restait dans le conteneur. Si vous l'aviez enregistré, la prochaine sauvegarde échoue avec cette raison : saisissez un dossier monté ou, dans l'add-on, un dossier dans `/data`.

### Nouveautés de la version 5.13.1

- **Paramètres → Sauvegarde automatique** : une copie qui ne passe pas le contrôle d'intégrité n'est pas gardée, et aucune sauvegarde plus ancienne n'est supprimée pour elle. Dans la 5.13.0 elle était gardée, et les nouvelles tentatives de chaque heure sur une base endommagée pouvaient remplacer toutes les bonnes sauvegardes. Les fichiers déjà dans le dossier ne sont pas touchés : si dans la 5.13.0 la carte disait *integrity check*, les copies écrites à partir de ce moment sont endommagées.
- **Restaurer la base de données** garde le mot de passe défini dans *Paramètres → Accès*. Avant, une sauvegarde plus ancienne que le mot de passe laissait Mate ouvert au réseau. Si aucun mot de passe n'est défini, celui de la sauvegarde revient.
- **Navigation** : le lieu trouvé par une recherche est affiché comme du texte. Il vient du service de recherche (par défaut OpenStreetMap, que chacun peut modifier), et la page le lisait comme du HTML.
- **Accès** : une lettre accentuée dans `MATE_AUTH_PASSWORD` ne fait plus échouer la connexion. La carte apparaît aussi sous l'add-on Home Assistant : le mot de passe est pour le port 4000, si vous l'avez ouvert ; le panneau ne le demande jamais.

### Nouveautés de la version 5.13.0

- **Paramètres → Sauvegarde automatique** (#542, @moknik) : une fois par jour, à partir de l'heure choisie, Mate écrit une copie datée de la base de données (`leapmotor_mate-AAAAMMJJ-HHMM.db.gz`, le même format que l'Export, donc la Restauration l'accepte) dans un dossier et garde les plus récentes (14 par défaut). *Sauvegarder maintenant* en fait une tout de suite. Copier aussi `secret.key` est facultatif : sans, une restauration redemande le mot de passe et le PIN Leapmotor ; avec, quiconque peut ouvrir le dossier peut les déchiffrer. L'installation de Mate et son dossier de données lui-même sont refusés. Sous Docker, le dossier doit être un volume monté ; dans le module complémentaire Home Assistant, seul un dossier dans `/data` (p. ex. `/data/backup`) survit. Désactivée tant que vous ne l'activez pas.
- **Trajets** (#551) : quand la voiture envoie la batterie baissée avant le compteur kilométrique, un trajet que Mate n'a pas vu est reconstruit avec la batterie d'avant la baisse, et non 0 kWh. Sa durée reste vide, car ces relevés ne disent pas quand il a été fait.
- **Événements** (#552, @moknik) : le déplacement du pare-soleil à un pourcentage apparaît comme *Régler le pare-soleil*.

### Nouveautés de la version 5.12.0

- **Recharges** (#547, @arekm) : la carte de la recharge en cours indique depuis combien de temps elle dure, l'énergie mise dans la batterie et la fin annoncée par la voiture, avec la ligne de ce que disent ses relevés (température de la batterie et extérieure, puissance moyenne). Sur le graphique de recharge, le *Temps restant* de la voiture au-delà de deux heures est en heures.
- **Recharges comptées juste** (#547, @arekm) : une recharge en pause câble branché se termine après sa pause ; une recharge débranchée pendant que Mate ne voyait pas la voiture compte jusqu'au plein si plus de 15 minutes se sont écoulées ; le premier relevé d'une recharge est le sien ; la fin estimée ne se trompe plus d'une heure au changement d'heure. Les recharges enregistrées gardent leurs chiffres.
- **Commandes** (#548, @moknik) : sur une B10, la tuile du Pare-soleil a un curseur par pas de 5 %. La voiture sait seulement ouvrir ou fermer : Mate chronomètre le mouvement et l'arrête par la commande inverse, puis corrige d'après la position lue sur la voiture, en trois passes au plus. Les autres modèles gardent la barre et les deux boutons.

### Nouveautés de la version 5.11.0

- **Type par défaut des nouvelles recharges** (D#536) : dans les *Paramètres*, à côté de *Toujours à la maison*, il y a *Toujours en public*. Avec cette option, chaque nouvelle recharge est marquée AC ou DC à la fin, au prix de ce type. Mate ne peut pas reconnaître les HPC : elles sont marquées DC et se corrigent à la main, comme les gratuites et celles à la maison.
- **Statistiques → Graphiques** (#537, @arekm) : une vue prête change ce qui est dessiné et garde la période choisie, et la vue dessinée est marquée. Avant, chaque vue passait à une période à elle (*Pression des pneus* à 90 jours) : maintenant, pour voir la pression évoluer, choisissez une longue période. La fin d'une période du–au reste telle que réglée, même à la minute actuelle ou plus tard.

### Nouveautés de la version 5.10.5

- **Événements** (#534, @arekm) : les changements arrivés dans une même lecture de la voiture sont dans une seule bande, avec l'heure sur la première ligne seulement. La voiture donne une seule heure pour toute la lecture, leur ordre n'est donc pas connu ; avant, ils étaient l'un au-dessus de l'autre avec la même seconde, et une voiture verrouillée dans la même lecture qu'une porte qui se fermait pouvait sembler verrouillée avant la fermeture de la porte.

### Nouveautés de la version 5.10.4

- **Événements** (#532, @arekm) : un changement vu dans une seule lecture est affiché — une porte ouverte quelques secondes, le hayon ouvert pour charger les courses. Avant, un changement n'apparaissait que lorsque deux lectures de suite le confirmaient ; le pare-soleil attend toujours la deuxième. Une lecture sans le signal de la serrure, d'une porte, du hayon ou d'une vitre ne compte plus comme déverrouillée ou fermée. Les événements déjà enregistrés ne sont pas recalculés.
- **Configuration** (#533, @eliday15) : quand le compte se connecte mais n'a pas de voiture, l'assistant indique de partager la voiture avec ce compte depuis le compte propriétaire dans l'application officielle, ou d'attendre que le concessionnaire l'associe. La raison d'une détection échouée est écrite dans le journal.

### Nouveautés de la version 5.10.3

- **Recharges** (#530, @68pandreas) : une recharge arrivée à 100 % pendant que Mate ne voyait pas la voiture (réseau ou cloud absents plus de 15 minutes avant la première lecture à 100 %, câble toujours branché) compte son énergie jusqu'à 100 %. Avant, elle ne comptait que jusqu'au dernier pourcentage vu en charge. Les recharges déjà enregistrées sont recalculées une fois.
- **Événements** (#529, @arekm) : les portes avant s'appellent *Porte avant gauche* et *Porte avant droite*, aussi dans les notifications ntfy, au lieu de conducteur et passager, inversées sur les voitures à conduite à droite.

### Nouveautés de la version 5.10.2

- **Se déconnecter** : dans *Paramètres*, la carte *Véhicule*, avec *Se déconnecter* et *Supprimer le compte / Réinitialiser*, s'affiche aussi quand Mate n'a pas encore lu la voiture (l'aperçu indique «En attente des premières données»). Avant, elle n'apparaissait qu'après la première lecture, et sans elle on ne pouvait pas se déconnecter et refaire la configuration avec un autre utilisateur ou mot de passe.

### Nouveautés de la version 5.10.1

- **T03** (#510, @chengler) : sur la T03, la tuile *Clim AUTO* devient *Clim*, un seul interrupteur comme dans l'application officielle : elle est allumée dès que la climatisation tourne, *Désactiver* l'arrête et *Activer* relance le dernier mode lu par Mate pendant qu'elle tournait (Froid, Chaud ou Ventiler ; Froid si aucun n'a été lu). La T03 n'a pas de mode AUTO.

### Nouveautés de la version 5.10.0

- **Graphiques** (#525, @arekm) : chaque graphique a une ligne horizontale discrète à chaque nombre de son échelle, pour situer une valeur sans survol : trajets, recharges, historique des pneus, Statistiques, Santé de la batterie, classement de consommation et rapport mensuel.
- **Santé de la batterie** (#525, @arekm) : l'échelle de la capacité estimée par recharge va par pas entiers, chaque nombre étant la valeur de sa ligne (40, 45 … 75) ; le classement de consommation et la perte à l'arrêt affichent jusqu'à deux décimales.

### Nouveautés de la version 5.9.1

- **T03** (#510, @chengler) : sur la T03, la carte Climatisation n'a plus la tuile *Éteindre A/C*. *Désactiver* sur la tuile allumée (froid, chaud ou ventilation) envoie le même arrêt complet ; l'application officielle n'a pas ce bouton non plus.

### Nouveautés de la version 5.9.0

- **Aperçu** (#520, @arekm) : pendant la recharge, la pastille de recharge indique aussi à quelle vitesse la batterie se remplit, « +7,4 %/h », et à quelle vitesse l'autonomie augmente, « Autonomie +30 km/h ». Les deux sont mesurées sur la dernière demi-heure de relevés de la voiture, d'une hausse du niveau à une autre. La ligne apparaît quand le niveau a monté deux fois, et pas à 100 %.
- **Aperçu** (#523, @Dawe02) : sur la carte d'état, *État* a sa propre ligne, avec *Vitesse* et *Rapport* en dessous, pour que le mot tienne dans toutes les langues.
- **Diagnostic** (#524, @arekm) : la section de l'historique des trajets du cloud du paquet décrit aussi les enregistrements de recharge du cloud : leur période, le type que le cloud leur donne et combien portent une position.

### Nouveautés de la version 5.8.0

- **Statistiques** (#519, @arekm) : la page est divisée en onglets, chacun à sa propre adresse : *Totaux*, *Consommation*, *Énergie*, *Mois*, *Graphiques*. *Graphiques* trace n'importe quel relevé de la voiture sur jusqu'à 90 jours, avec une bande de ce que faisait la voiture, des bandes d'événements choisis et six vues prêtes (*Perte à l'arrêt*, *Recharge*, *Pression des pneus*, *Habitacle*, *Conduite*, *Sécurité*). *Mois* ouvre le mois le plus récent la première fois qu'il est affiché.
- **Événements** (#519) : la page ne lit que les événements autour de sa période : mêmes lignes, lues plus vite.

### Nouveautés de la version 5.7.1

- **Aperçu** (#521, @arekm) : la carte *Dernière recharge* commence par le jour et les heures de la recharge, « 03 déc 2026 » et « 21:10 → 04 déc 05:40 », comme sa ligne dans *Recharges* les indique.

### Nouveautés de la version 5.7.0

- **Carte** (D#518, @Kejanj) : pendant que la voiture roule, la page Carte trace le trajet en cours par une ligne rouge qui s'allonge, et l'enlève quand le trajet se termine. La case qui masque la voiture la masque aussi.
- **T03** (#510, @chengler) : sur la T03 le dégivrage disparaît (Commandes, programmation de la climatisation, bouton Home Assistant, commande) : la voiture l'ignore et l'app officielle ne le propose pas pour elle.

### Nouveautés de la version 5.6.2

- **Statistiques** (#517, @arekm) : nouveaux libellés pour les sessions de recharge, le bouton de repli et la régénération par jour ; les nombres de la courbe de température utilisent la virgule décimale de la langue.
- **Démo** (#517) : elle se termine au moment où elle est générée, dans une recharge en cours.

### Nouveautés de la version 5.6.1

Les notifications ntfy de 5.6.0 n'utilisent que des modules que l'app MateDesktop embarque. Rien d'autre ne change.

### Nouveautés de la version 5.6.0

- **Consommation de conduite** (D#512, @nico89612) : un trajet avec une attente en P voiture allumée affiche la consommation en roulant, avec « dont X kWh à l'arrêt » sous l'énergie ; la page du trajet affiche aussi le chiffre du trajet entier. L'énergie et le coût du trajet ne changent pas.
- **Carnet de route** (D#513, @synb10se) : chaque trajet a un type (Professionnel / Privé), un motif et un partenaire, dans la carte de la note de la page du trajet et dans l'export CSV des trajets.
- **Notifications ntfy** (D#515, @maginius) : Réglages → *Notifications ntfy* envoie les changements de la page Événements (verrouillage, portes, vitres, câble, climatisation, READY…) à un sujet ntfy. Désactivées tant qu'on ne les active pas ; au départ aucun groupe n'est coché ; *Envoyer un test* envoie un message.
- **Verrouiller voiture allumée en P** (D#507, @RickvDijk) : Verrouiller passe alors que la voiture est encore allumée, quand sa dernière lecture a moins d'une minute et indique 0 km/h et rapport P. Toutes les autres commandes restent refusées dans cet état, comme avant.
- **Commandes confirmées par la voiture** (D#511, @chengler) : une commande que le cloud a seulement acceptée apparaît sur la page Événements comme vue dans l'état de la voiture après n s, ou non vue en 60 s.
- **Climatisation du T03** (#510, @chengler) : les tuiles Froid / Chaud / Ventilation et le recyclage affichent l'état de la voiture.
- **kWh de la borne** (D#505, @synb10se) : le champ des kWh fournis par la borne apparaît dès que le type d'une nouvelle recharge est choisi.

### Nouveautés de la version 5.5.0

**Une révision enregistre plusieurs opérations à la fois.** Sur la page Entretien, **+ Enregistrer une
révision** prend les opérations faites lors d'une même visite, cochées dans une liste, avec la date, le
compteur, le coût total et une note saisis une seule fois (merci à @VladimirB78). La révision entre au
carnet comme une seule entrée avec ses opérations, et la prochaine échéance de chaque opération avance.

### Nouveautés de la version 5.4.2

**Un trajet que la voiture renvoie plus tard n'apparaît qu'une fois.** Parfois, après des heures sans
nouvelles, la voiture envoie d'un coup les relevés d'un trajet déjà fait, chacun avec l'heure à laquelle
elle l'envoie. Mate affichait ce trajet une seconde fois, à la mauvaise heure. Quand l'historique du
cloud Leapmotor a le même trajet, les deux n'en font plus qu'un : les heures de l'historique, et le
parcours, le compteur et la batterie des relevés.

### Nouveautés de la version 5.4.1

**Un formulaire refusé dit pourquoi.** Quand Mate refuse un formulaire — *Corriger les heures* avec un
intervalle plus large, *Modifier* une recharge saisie à la main avec une valeur manquante, et les autres —
la raison apparaît en rouge sous le formulaire, au lieu de *Cette partie n'a pas pu être chargée. (400)*
(merci à @matttiaromano).

### Nouveautés de la version 5.4.0

**Les horaires d'une recharge récupérée peuvent être corrigés.** Une recharge *✨ détectée
automatiquement* commence et finit aux deux relevés entre lesquels Mate l'a vue. *✏️ Corriger les
heures* déplace le début et la fin à l'intérieur de cet intervalle : l'énergie et les niveaux de
batterie restent ceux relevés, un coût calculé par Mate suit le nouveau début. Un coût saisi à la main
reste tel quel. L'intervalle ne peut que se réduire ; pour revenir à l'intervalle complet, supprimez la
recharge et récupérez-la à nouveau (@matttiaromano, #501).

**Sous le graphique de la température, la pente d'une droite.** Dans *Statistiques → Consommation vs
température extérieure*, une ligne indique de combien de kWh/100 km la consommation change tous les
10 °C de plus selon une droite tracée sur les mêmes trajets, avec son r². Elle n'est pas envoyée à Home
Assistant (D#498).

### Nouveautés de la version 5.3.1

**Le croate.** Mate parle croate : *Paramètres → Langue → Hrvatski* (merci à @daleonidas).

### Nouveautés de la version 5.3.0

**Le graphique de température lit les bons trajets et dit à quel point sa courbe est sûre.** Dans
*Statistiques → Consommation en fonction de la température extérieure*, chaque point est un trajet des deux
dernières années avec la consommation qu'affiche *Trajets*, un trajet fusionné est un seul point et les
trajets longs pèsent davantage dans la courbe. Une bande ombrée dit à quel point la courbe est sûre, et en
pointant le graphique on lit la valeur de la courbe à cette température avec son ±. Les quatre nombres
envoyés à Home Assistant sont calculés de la même façon (@arekm, #503).

**Trajets fusionnés d'une voiture à prolongateur d'autonomie, et pages plus légères.** Un trajet fusionné
avec un plein entre ses segments ne compte plus le plein comme de l'essence brûlée, et un trajet dont le
générateur a tourné dans un segment quelconque n'a pas de consommation électrique. *Aperçu*, *Trajets* et
la page d'un trajet ne lisent que l'historique autour des trajets qu'ils affichent (@arekm, #502).

**Les nouveaux trajets sont de nouveau complétés après une nuit chargée.** Quand la base de données était
occupée au mauvais moment, la température extérieure, le dénivelé et le getEC des nouveaux trajets
s'arrêtaient jusqu'au redémarrage de Mate ; le passage suivant les complète désormais (@arekm, #504).

### Nouveautés de la version 5.2.1

**Une charge derrière des données figées n'est plus écartée.** Quand le cloud continue de servir les
mêmes données pendant des jours et que la voiture est chargée entre-temps, la seule trace est un niveau de
batterie qui saute en une lecture. Mate mesurait cette charge depuis la lecture précédente, 30 secondes, et
l'écartait comme impossible. Elle commence maintenant à la première lecture du niveau dont elle est partie ;
son début et sa durée sont une borne, pas les vrais. *Paramètres → Récupérer les charges manquées* la trouve
aussi, même une charge perdue avant la 5.2.1 (@matttiaromano, #501).

### Nouveautés de la version 5.2.0

**La tendance de la consommation avec la température est une courbe, et ses nombres arrivent dans Home
Assistant.** Dans *Statistiques*, la tendance de *Consommation en fonction de la température
extérieure* était une droite ; c'est maintenant une courbe, a·T³ + b·T² + c·T + d, tracée seulement
entre le trajet le plus froid et le plus chaud. Sous le graphique, la formule avec ses quatre nombres et
son r². Avec MQTT activé, les mêmes nombres deviennent les capteurs `Consumption Trend a`…`d`, et sur
une voiture à prolongateur d'autonomie `Fuel Trend a`…`d`, pour qu'une automatisation transforme une
température prévue en consommation (@hristouzunovaz, D#498).

### Nouveautés de la version 5.1.1

**Les trajets enregistrés avant la 3.10.6 rendent les kilomètres d'un silence.** Jusqu'à la 3.10.6, un
trajet qui s'ouvrait après un silence du cloud prenait son départ dans la dernière lecture avant le
silence, et emportait donc les kilomètres parcourus pendant celui-ci : un trajet de 1 km pouvait en
afficher 59. Au premier démarrage, la 5.1.1 réécrit ces trajets à partir de la lecture qui les a ouverts,
et déplace les kilomètres dans *Kilomètres mesurés hors contact*, sur *Statistiques* et au-dessus du
calendrier des *Trajets*. Les trajets enregistrés avec la 3.10.6 ou après ne changent pas (@adoewa, #497).

### Nouveautés de la version 5.1.0

**Un carnet sur la page Entretien.** Notez avec sa date ce qui arrive à la voiture : changements de
pneus, modifications, pannes, dommages, chacun avec une note et, si vous voulez, son coût. Laissez le
compteur vide et Mate prend celui qu'il a lu ce jour-là. Un entretien du programme officiel prend aussi
un coût (D#493, @DanielBrol).

**Pneus été et hiver depuis le carnet.** Les kilomètres de chaque train partent du jour où son entrée dit
qu'il a été monté : le changement peut tomber un jour différent chaque année, et vous pouvez ajouter les
kilomètres que chaque train avait faits avant Mate. Les deux jours fixes de la 5.0.0 deviennent une seule
fois une entrée par changement, avec les mêmes totaux, et leur carte dans *Paramètres* disparaît (D#493).

**La dernière charge à 100 %.** La page *Santé de la batterie* montre la dernière charge terminée à
100 %, son jour, il y a combien de temps et où. Une batterie LFP a besoin d'une charge à 100 % de temps en
temps pour que ses cellules s'équilibrent et que son niveau soit bien mesuré ; la page ne fixe pas de
limite à elle (D#490, @Tommy73LMB05).

### Nouveautés de la version 5.0.1

**Une commande depuis Home Assistant ne perd plus le PIN de la voiture.** Une commande envoyée via MQTT
pendant que Mate enregistrait une lecture pouvait partir sans PIN et être refusée avec « Vehicle PIN is
missing », et la lecture de ce moment était perdue (« Frame processing failed »). Le poller de Mate
utilise désormais sa base de données depuis un seul thread à la fois (@chengler, #495).

### Nouveautés de la version 5.0.0

**Pneus été et hiver, chaque train avec ses kilomètres.** Désactivé tant que vous ne l'activez pas dans
*Paramètres → 🛞 Pneus été et hiver*. Choisissez le jour de pose des pneus hiver et celui des pneus été ;
les jours se répètent chaque année. La page *Entretien* affiche alors le train monté, les kilomètres de
cette saison et le total de chaque train, comptés depuis le compteur kilométrique dont Mate dispose déjà,
saisons passées comprises (D#493, @DanielBrol).

### Nouveautés de la version 4.31.0

**Un mot de passe coupé par l'application Leapmotor est signalé.** L'application peut ne garder que les 16
premiers caractères d'un mot de passe, sans avertir. Quand le cloud en refuse un plus long, l'assistant de
configuration dit d'essayer ses 16 premiers caractères (#492, @arekm ; #482).

**Les lignes de la vue d'ensemble se ferment à niveau.** Sur une voiture qui n'envoie pas certaines
températures, une ligne restait à moitié vide : une T03 montrait *Cible clim* seule dans la moitié
gauche (#491, @matttiaromano).

### Nouveautés de la version 4.30.0

**Home Assistant règle la température de la climatisation.** Un nouveau nombre modifiable, *AC Target
Temperature* (18–32 °C), règle la consigne comme la page *Commandes* : la climatisation garde son mode, sa
ventilation et son recyclage. Le capteur *AC Target* reste tel quel (#489, @michapr).

### Nouveautés de la version 4.29.0

**L'Aperçu avertit pour un pneu.** Sous les températures de l'*Aperçu*, la ligne *Pression des pneus*
donne le mot du pire pneu : *Trop basse* ou *Trop élevée* en rouge, *Basse* ou *Élevée* en orange, *Normale*
en vert, selon la même règle que les pneus de *Véhicule* (l'alarme de la voiture elle-même ou moins de
2,0 bar, c'est trop bas). C'est un lien vers *Véhicule* ; en pointant un avertissement, les pneus
apparaissent (D#483, @michapr).

**Deux trajets avec la voiture sans signal entre eux restent deux mises sous tension.** Une voiture garée
là où elle n'atteint pas le cloud ne réunit plus le trajet d'avant et celui d'après en un seul, et le trajet
ne demande plus d'être fusionné avant *Convertir avec les données officielles* (#487, @michapr).

**Le paquet de diagnostic contient les relevés des recharges** des 10 dernières AC et 10 DC, et indique
l'horloge de chacune de ses heures (#485, @arekm).

### Nouveautés de la version 4.28.0

**La pression de chaque pneu jour par jour.** Sous les pneus de *Véhicule*, le graphique *Pression des
pneus par jour* trace la pression la plus basse (trait plein) et la plus haute (pointillés) de chaque pneu
pour chaque jour, sur 30 ou 90 jours, avec en dessous la température extérieure des mêmes jours si tu l'as
activée. En pointant un jour, chaque pneu donne sa plus basse – plus haute. Un jour sans relevé est un trou.
L'historique commence avec cette mise à jour (D#483, @michapr).

**Le carburant d'une voiture à prolongateur d'autonomie dans Home Assistant.** Trois capteurs MQTT :
`Fuel Level` (%), `Fuel Volume` (L) et `Fuel Range` (km). Un réservoir vide vaut 0 ; une voiture 100 %
électrique ne les reçoit pas (#481, @michapr).

**Quand la recharge doit se terminer.** Sur l'Aperçu, en pointant ou en touchant la pastille de recharge,
s'affiche *Fin vers 14:40*, l'heure que *Recharges* montre sous *Temps restant*, où l'on lit aussi
désormais *Fin vers*. Par @arekm (#484).

### Nouveautés de la version 4.27.1

**Une page qui se recharge seule laisse ce que tu as tapé.** Une note ou un chiffre tapé et non enregistré
retient maintenant le rechargement de la page jusqu'à ce que tu l'enregistres ou l'annules (*Annuler*, là où il existe) : une
note de trajet tapée puis laissée d'un clic ailleurs disparaissait au rechargement suivant. Par @arekm
(#479).

**La fin d'une recharge recharge la page Recharges quand tu ne l'utilises pas.** Elle se rechargeait aussitôt,
quoi que tu fasses, et remontait en haut. Maintenant elle attend comme Trajets à la fin d'un trajet, garde ta
position, et affiche aussi une recharge suivie de la suivante entre deux mises à jour (#479).

**Une recharge saisie à la main demande une date que Mate sait lire.** Le champ de date d'un navigateur
accepte une année à cinq chiffres : une recharge passée saisie avec l'année 72026 était enregistrée, restait
pour toujours la *Dernière recharge* de l'*Aperçu*, avec SoC 0% → 0%, et restait introuvable sur la
page *Recharges*. Mate refuse maintenant une date qu'il ne sait pas lire, l'*Aperçu* affiche « — »
pour un SoC que la recharge ne porte pas, et une recharge déjà enregistrée avec une telle date est listée
au-dessus du calendrier de *Recharges*, pour corriger sa date avec ✏️ *Modifier* ou la supprimer
(@ebagnoli, #451).

### Nouveautés de la version 4.27.0

**Le trajet en cours est sur la page Trajets, en direct.** Pendant que la voiture roule, le haut de
*Trajets* affiche *🚗 En conduite* : LIVE ou l'âge du dernier relevé, l'heure de début du trajet, la
distance parcourue jusque-là, le niveau de charge au départ et maintenant, et le graphique *Données du
trajet*, mis à jour toutes les 30 secondes. Quand le trajet se termine, la page se recharge une fois pour
l'afficher parmi les trajets, quand tu ne l'utilises pas, et garde ta position. Par @arekm (#477).

**Une page qui se recharge seule garde ta position.** *Santé de la batterie*, un trajet et les autres pages
qui se rechargent seules toutes les 30 secondes reviennent là où tu lisais, même quand un bloc de la page
arrive un instant plus tard (#476).

### Nouveautés de la version 4.26.0

**La « ← » ramène d'où tu viens.** Dans Home Assistant il n'y a pas de bouton Retour : la « ← » en haut
d'une page est le chemin du retour. Un trajet ouvert depuis les *Trajets récents* de l'Aperçu, depuis
*Trajets similaires* ou depuis une recherche dans Trajets a maintenant « ← Aperçu », « ← Trajets
similaires » ou « ← Trajets », et y ramène avec la ligne du trajet à l'écran. Une recharge ouverte depuis
un trajet (⚡ ▸ *Voir la recharge →*) ramène au trajet, et une recharge ouverte depuis un lieu de recharge
sur la Carte ramène à la Carte, au même centre et au même zoom. Les flèches ‹ › gardent le chemin du
retour, et la Carte garde sa vue quand tu recharges la page. Par @arekm (#473, #474).

**Une recherche dans Trajets reste dans l'adresse.** En rechargeant tu retrouves la même recherche, et dans
Trajets et Recharges *Retour au calendrier* ouvre le mois que montrait le calendrier, pas celui sur lequel
la page s'était ouverte.

**Chaque voiture a sa Référence SoH.** Avec deux voitures, la santé batterie les mesurait toutes les deux
sur une seule référence, et la régler pour l'une changeait celle de l'autre (#472). Ouvre *Paramètres →
Batterie* avec chaque voiture sélectionnée et vérifie sa *Référence SoH*.

### Nouveautés de la version 4.25.0

**Une version de sécurité : mettez à jour.** Une page web d'un autre site pouvait piloter un Mate sans mot de
passe, portes comprises. Sans mot de passe, Mate ne répond plus qu'aux noms d'un réseau domestique : une
adresse IP, `localhost`, un nom sans point, `.local`, `.lan`, `.home`, `.home.arpa`, `.internal`. Si vous
l'ouvrez par un nom public (un nom DuckDNS, un nom Tailscale `*.ts.net`, un proxy inverse qui transmet son nom
public), définissez un mot de passe dans *Paramètres → Accès*, en ouvrant Mate par son adresse sur votre
réseau, ou indiquez ce nom dans `MATE_ALLOWED_HOSTS` (voir `.env.example`).

**Aussi dans cette version.** Avec un mot de passe, reconnectez-vous une fois après la mise à jour, et changer
le mot de passe déconnecte tous les autres. Le jeton de Home Assistant ne part vers un nom public que par une
connexion vérifiée. En module complémentaire, le panneau ne change pas ; le port 4000, si vous l'avez ouvert,
refuse les formulaires et les cadres d'autres sites. L'application de bureau a besoin de MateDesktop 1.2.3
pour cette version ; la 1.2.2 demande de télécharger une application plus récente.

### Nouveautés de la version 4.24.0

**Le tchèque.** Mate parle tchèque : *Paramètres → Langue → Čeština* (merci à @petrw1).

**Un interrupteur pour le dénivelé.** *Paramètres → Valeurs par défaut des trajets → Dénivelé et température du
trajet* : décochez-le et Mate n'envoie plus de lui-même la trace GPS d'un trajet terminé à Open-Meteo. Le
bouton **Calculer le dénivelé** sur la page d'un trajet le recherche toujours quand vous l'utilisez.

**Une voiture garée reste où elle est.** Une voiture garée à l'ouest de Greenwich ou au sud de l'équateur ne
saute plus au point symétrique quand ses lectures GPS perdent leur signe moins. La *Location* de Home Assistant
garde la dernière position quand la voiture n'en a pas, et une voiture qui n'envoie pas la pression des pneus
l'affiche comme inconnue, pas 0 bar.

**La recharge, lue dans le bon sens.** Une voiture branchée qui alimente sa climatisation depuis la batterie
n'est plus affichée en charge, et une recharge que la voiture met en pause reste une seule recharge.

### Nouveautés de la version 4.23.0

**La Carte montre où se trouve la voiture.** Sur la Carte, un repère donne maintenant la dernière
position connue de la voiture, comme dans l'Aperçu, et suit la voiture tant que la page est ouverte ; la
vue de la carte reste où vous l'avez mise. Pour le masquer, décochez *Dernière position connue* sur la
ligne sous la carte : la page retient votre choix.

### Nouveautés de la version 4.22.0

**Les trajets récents sont les lignes de Trajets.** Dans Aperçu, *Trajets récents* montre maintenant
chaque trajet comme sa ligne dans Trajets, sans le parcours : d'où il est parti et où il est arrivé, la
batterie avant et après, l'énergie consommée et d'où vient ce chiffre (*Mesurée par la voiture*, par
exemple). Aperçu ne donne pas de coût ; les listes de Trajets, si. Dans Trajets, chaque ligne donne
maintenant ses kWh entre la distance et la consommation, et une ligne à côté de la barre latérale garde
entiers les lieux de départ et d'arrivée ; un lieu encore coupé donne son nom complet au survol de la souris.

### Nouveautés de la version 4.21.0

**Les recharges gratuites ont leur propre part dans Domicile / Public.** Dans Recharges, une recharge de
type **Gratuit** comptait comme Publique ; elle a maintenant sa propre part vert citron et une tuile
**🆓 Gratuit**, affichée seulement s'il y en a une. Une recharge à domicile que vous avez marquée
gratuite (solaire, par exemple) reste sous Domicile. La légende des deux anneaux est plus compacte :
chaque type donne ses sessions et son nom, et en dessous ses kWh et sa part.

### Nouveautés de la version 4.20.0

**Trajets indique l'énergie consommée.** Une cinquième tuile dans Trajets donne l'énergie consommée par
tous vos trajets, le même chiffre que l'*Énergie consommée* des Statistiques, et l'en-tête d'un jour, la
bande du mois et le total d'une recherche donnent aussi leurs kWh. La carte d'énergie ajoute la *Conso
totale* de la voiture à côté de la distance et de la moyenne ; les deux peuvent différer un peu, car le
cloud compte par date et Mate par les trajets qu'il a enregistrés. Les mois et années des Statistiques
s'additionnent maintenant exactement à l'*Énergie consommée*.

### Nouveautés de la version 4.19.0

**Le ventilateur a les vitesses de la voiture.** Le cloud indique à Mate combien de vitesses a le
ventilateur de la climatisation à distance de chaque voiture. Sur une voiture qui en a plus de sept, comme
un B10 avec neuf, la page Véhicule indique « x / 9 », le curseur du ventilateur dans Commandes va de 1 à 9
et le nombre *Fan Level* de Home Assistant monte jusqu'à 9. Les autres voitures restent de 1 à 7.

**La récupération d'un trajet compte le temps que représente chaque lecture.** Chaque lecture au freinage
compte maintenant le temps depuis la lecture précédente de la voiture, et non l'intervalle d'interrogation :
les nouveaux trajets indiquent donc plus de récupération qu'avant. Les trajets déjà enregistrés gardent
leur valeur.

### Nouveautés de la version 4.18.1

**Le traceur Location dans Home Assistant suit la zone de la voiture.** Le device_tracker
`Location` que Mate publie sur MQTT indiquait `home` dès que la voiture envoyait une position, où
qu'elle soit. Il indique maintenant la zone des coordonnées de la voiture : `home`, `not_home` ou le
nom d'une autre de vos zones ; sans GPS, il indique `not_home`. Une automatisation qui s'en servait
pour savoir si la voiture est à la maison voit maintenant la voiture partir.

### Nouveautés de la version 4.18.0

**Chaque voiture a son propre code PIN d'opération.** Dans *Paramètres → Véhicule*, le formulaire
indique « Code PIN d'opération de cette voiture », avec le modèle et la fin du VIN ; avec deux
voitures, on choisit d'abord la voiture (« Toutes les voitures » n'existe plus). Le code PIN saisi là
est celui qu'utilisent les commandes : avec une seule voiture, il pouvait être enregistré là où les
commandes ne le lisaient pas. Un code PIN enregistré par une version précédente devient celui de la
voiture au démarrage de Mate. Une commande vers une voiture sans code PIN n'est pas envoyée, et la page
indique de le saisir dans Paramètres → Véhicule. Si après la mise à jour une commande est refusée pour
un code PIN erroné, saisissez-le là une fois de plus.

### Nouveautés de la version 4.17.0

**Le panneau de recharge indique quand la recharge se termine.** Sur la page *Recharges*, *État de charge*
affiche sous le temps restant l'heure de fin de la recharge, par ex. « Fin vers 14:30 », avec le
jour quand elle se termine un autre jour. Le calcul part du moment où la voiture a mesuré les minutes
restantes : une lecture vieille de quelques minutes ne la déplace pas.

### Nouveautés de la version 4.16.3

**Une wallbox qui a déménagé est retrouvée.** Mate apprend où se trouve votre wallbox à partir des
recharges qu'elle a mesurées, et n'attribue son compteur qu'aux recharges à cet endroit. Après un
déménagement, les recharges à domicile restaient sans lui. Désormais, une recharge éloignée de cet endroit
lit quand même le compteur et le garde s'il a augmenté avec la voiture (plus de 2 kWh, jamais immobile
pendant que la voiture chargeait) ; ces recharges déplacent l'endroit vers votre nouveau domicile. Les
recharges enregistrées avant cette version ne changent pas.

### Nouveautés de la version 4.16.2

**La carte prend l'écran sur lequel elle est.** La carte de la page *Carte* occupe désormais toute la
largeur de la page et s'arrête là où la ligne du dessous, avec *Trajets affichés* et *Bornes affichées*,
tient encore à l'écran : plus grande sur un grand moniteur, plus petite sur un portable, 400 px au moins.
Elle suit la fenêtre quand vous la redimensionnez.

### Nouveautés de la version 4.16.1

**Un T03 affiche son objectif de recharge.** Sur un T03, la carte *Objectif de la recharge programmée* de la
page Recharges restait vide juste après un enregistrement, et le *Charge Limit* de Home Assistant restait
inconnu : l'état de la voiture ne le contient pas. Mate le lit désormais dans le plan de recharge de la
voiture, qui le contient.

### Nouveautés de la version 4.16.0

**La carte de l'Aperçu trace le dernier trajet du jour.** Sous le point de la voiture, la carte *Dernière
position connue* trace désormais l'itinéraire du dernier trajet : celui en cours pendant que vous roulez, et
celui terminé aujourd'hui pour le reste de la journée. Les lignes sont celles de la page du trajet. Après
minuit la carte est de nouveau vide.

**Les commandes ne sont plus refusées à cause d'une horloge d'ordinateur en retard de quelques secondes.**
Avant une commande, Mate regarde l'heure de la dernière lecture de la voiture, et refusait une lecture datée
après l'horloge de l'ordinateur (*Command not sent: state_timestamp_invalid*). Une lecture jusqu'à une minute
en avance compte désormais comme actuelle.

### Nouveautés de la version 4.15.12

**Sur la T03, la carte de l'objectif de recharge dit ce qu'elle est.** La carte *Objectif de la recharge
programmée* de la page Recharges disait que son nombre n'est pas la limite haute de l'application de la
voiture. Sur la T03, il l'est : un propriétaire a réglé 92 % puis 90 % depuis la carte, et l'application
officielle a affiché chacun comme limite haute de recharge. Sur une voiture à programmation simple, comme
la T03, la carte le dit désormais.

### Nouveautés de la version 4.15.11

**Le compteur kilométrique sur MQTT ne tombe plus à 0 km.** Quand une lecture de la voiture ne porte pas
le compteur, comme certaines de la T03, Mate publiait 0 km sur MQTT (le capteur du compteur dans Home
Assistant) et envoyait 0 km à ABRP. Une telle lecture ne publie désormais rien pour le compteur : le
capteur garde la dernière valeur, comme le faisait déjà l'autonomie, et ABRP ne reçoit pas de compteur.

### Nouveautés de la version 4.15.10

**La santé de la batterie ne lit plus une température absente comme 0 °C.** Sur une voiture qui n'envoie
pas la température de sa batterie, comme la T03, une lecture faite par la page web pendant une recharge
enregistrait 0 °C, et la *Santé de la batterie* écartait la recharge comme faite à froid. Une température
absente reste désormais vide, et les 0 °C déjà enregistrés d'une telle voiture ne sont plus pris pour des
mesures.

### Nouveautés de la version 4.15.9

**La santé de la batterie compte les recharges d'une T03.** La T03 envoie son niveau de batterie en
points entiers, et la page *Santé de la batterie* prenait chaque point gagné pendant une recharge AC pour
un recalibrage de la batterie, et laissait la recharge de côté : la page restait sans valeur. Désormais
un point à la fois est une montée normale ; un vrai saut écarte toujours une recharge. Les recharges déjà
enregistrées comptent aussi.

### Nouveautés de la version 4.15.8

**L'assistant de configuration propose les packs du prolongateur d'autonomie.** Une C10 ou une B10 avec
prolongateur d'autonomie peut choisir son pack (*28.4 kWh — REEV* ou *18.8 kWh — REEV*) sous *Pack
batterie* dans l'assistant de configuration. Jusqu'ici la version officielle les laissait hors de la
liste.

**Le paquet de diagnostic montre ce que le cloud a répondu.** Avec *Infos système* coché, le fichier de
*Paramètres → Diagnostic → Télécharger le diagnostic* contient une section avec les réponses du cloud aux
dernières requêtes de Mate : combien par adresse, et chaque connexion, renouvellement et réponse refusée,
avec son heure. Elle ne contient ni paramètres, ni VIN, ni jetons.

### Nouveautés de la version 4.15.7

**La santé de la batterie compte une recharge fusionnée en entier.** Une recharge que la voiture a
enregistrée en plusieurs morceaux et qui a été réunie en une seule séance (par Mate après une courte pause,
ou à la main avec *Fusionner avec la précédente* sur la page *Recharges*) donne maintenant à la page *Santé
de la batterie* l'énergie de tous ses morceaux. Jusqu'ici seul le premier morceau comptait : la recharge
restait hors du graphique, ou donnait une capacité calculée sur une partie seulement de la séance.

### Nouveautés de la version 4.15.6

**Le capteur MQTT de la prise suit le câble.** Avec MQTT activé, le capteur *Plug Connected* (et
`evcc/plugged` pour EVCC) est désormais allumé chaque fois que l'Aperçu montre le câble : aussi après
la fin d'une recharge, ou pendant qu'une recharge attend sa programmation, le câble encore branché.
Jusqu'ici il suivait seulement la session de recharge, et s'éteignait le câble encore branché.

**L'image de la voiture s'affiche tout de suite.** Pendant la recharge, l'Aperçu montre tout de suite la
voiture avec son câble et met l'animation de recharge à sa place dès qu'elle est prête, au lieu d'une
carte vide pendant quelques secondes. Après un redémarrage de Mate, la première image n'attend plus un
téléchargement non plus.

### Nouveautés de la version 4.15.5

**Santé de la batterie garde vos vues.** La page se met toujours à jour toute seule quand elle reste
ouverte, et désormais les vues choisies sur ses deux graphiques (*Distance*, *% perdu*, *par date*)
reviennent avec elle : elles sont gardées dans l'adresse de la page, comme un calendrier garde son mois.

**Le graphique d'une recharge en cours ne clignote plus.** À chaque mise à jour, toutes les 30 secondes,
la carte restait un instant sans graphique et la page en dessous sautait ; désormais le nouveau
graphique prend la place de l'ancien.

**La température extérieure après un redémarrage.** Quand Open-Meteo refuse la première demande après
un redémarrage de Mate, Mate garde la valeur de la dernière position de la voiture, si elle a moins de
20 minutes, au lieu de rester jusqu'à 20 minutes sans valeur.

### Nouveautés de la version 4.15.4

**La température extérieure sans GPS.** Quand le cloud n'envoie pas la position GPS d'une voiture à
l'arrêt, Mate demande la température extérieure à la dernière position connue de la voiture, tant que
le kilométrage n'a pas changé depuis. Jusqu'ici la valeur restait figée, et après un redémarrage de
Mate elle manquait.

### Nouveautés de la version 4.15.3

**La ligne de la wallbox reste avec la recharge.** Avec la wallbox activée et Home Assistant
configuré, Mate conserve désormais les mesures de la wallbox de chaque recharge à domicile : la ligne
verte *Wallbox (AC)* de son graphique ne disparaît plus quand Home Assistant efface son historique, et
le graphique s'ouvre plus vite. Une seule fois après la mise à jour, les lignes des recharges
précédentes sont copiées à partir de ce que Home Assistant conserve encore (#419, @arekm).

**Une aide (helper) de kWh personnalisés en Wh.** Avec le tarif *kWh personnalisés (Home Assistant)*,
une aide qui indique des Wh est désormais facturée en kWh (#419).

**Les heures des graphiques sur téléphone.** Sur un téléphone, les heures sous le graphique d'une
recharge ou d'un trajet ne se chevauchent plus.

### Nouveautés de la version 4.15.2

**Le graphique d'une recharge arrive à l'ouverture de sa ligne.** Dans le calendrier des Recharges, le
graphique d'une recharge est demandé dès que vous ouvrez sa ligne, même sur un téléphone où il se trouve
sous le bord de l'écran, et il dessine au plus une mesure par pixel de sa largeur : une recharge de nuit
s'affiche plusieurs fois plus vite. Ce qu'il dessine, ce sont de vraies mesures, et une pause coupe
toujours la ligne (#417, @arekm).

**Une ligne ouverte vient à l'écran.** Une ligne de recharge que vous ouvrez en bas de l'écran défile
maintenant, une fois son graphique dessiné, juste assez pour s'afficher en entier, ou jusqu'à son début
si elle est plus haute que l'écran. Les lignes ouvertes avec *Tout déplier* restent où elles sont
(#418, @arekm).

### Nouveautés de la version 4.15.1

**Une recharge se termine quand l'énergie cesse d'entrer.** Après une recharge, câble branché, la
voiture garde sa session de charge ouverte encore un moment. Mate termine maintenant la recharge quand
l'énergie cesse d'entrer : son heure de fin et sa durée sont celles de la recharge elle-même, et une fois
la batterie arrivée à la limite de charge réglée dans la voiture, l'Aperçu affiche *Charge terminée* au
lieu de *En charge* (#414, @arekm).

**Une ligne qui se termine un autre jour le dit.** Dans les calendriers Recharges et Trajets, une
recharge ou un trajet qui se termine le lendemain de son début affiche ce jour avant son heure de fin,
par exemple « 23:05 → 09 oct 06:40 » (#415, @arekm).

### Nouveautés de la version 4.15.0

**Une recharge se lit comme un trajet.** Dans le calendrier des Recharges, chaque recharge est désormais
une ligne, avec à côté une miniature de sa courbe ; un clic l'ouvre en dessous, avec l'énergie, la
température de la batterie, la température extérieure et la puissance moyenne, le graphique, la note et
les actions. *Tout déplier* ouvre toutes les lignes du jour. Avec Maj-clic, en faisant glisser ou en
maintenant un jour, on ouvre plusieurs jours à la fois, avec les totaux de la période et de chaque jour
(#412, @arekm).

**La puissance d'une recharge lente.** *État de charge* sur la page Recharges et la recharge en cours dans
l'Aperçu affichent maintenant aussi la puissance d'une recharge sous 3 A, ce qui sur une C10, à environ 720 V,
est une recharge à domicile sous environ 2,2 kW : ils affichaient 0,00 kW (#409).

**Une programmation enregistrée ici s'affiche tout de suite.** Après une plage de recharge enregistrée sur
la page *Programmation* et confirmée par la voiture, l'Aperçu affiche aussitôt la nouvelle plage, au lieu
de l'ancienne pendant jusqu'à 30 minutes (#395).

### Nouveautés de la version 4.14.2

**Un mot de passe refusé est nommé.** Quand Leapmotor refuse l'e-mail et le mot de passe que vous avez
donnés à Mate, l'Aperçu dit désormais « le mot de passe a été refusé » et vous renvoie au compte
Leapmotor dans les Paramètres, et Mate attend une heure avant de réessayer le même mot de passe, au lieu
de toutes les 5 minutes (#411). Un mot de passe que vous changez dans les Paramètres est essayé tout de
suite.

### Nouveautés de la version 4.14.1

**Une mesure reste avec sa voiture.** Sur un compte avec deux voitures, une mesure prise par Mate après
une commande, ou avec le bouton 🔄 Actualiser, pouvait être rangée sous l'autre voiture si vous changiez
de voiture dans la barre latérale pendant que le cloud répondait : cette voiture montrait alors une
journée de plusieurs milliers de kilomètres et une perte à l'arrêt qu'elle n'avait jamais eue. La mesure
est désormais toujours rangée sous la voiture dont elle vient (#338). Une ligne déjà rangée sous la
mauvaise voiture reste où elle est.

### Nouveautés de la version 4.14.0

**Mate n'écrit plus la note des recharges.** Jusqu'ici, avec les réglages par défaut, Mate écrivait une
note sur chaque recharge qu'il clôturait — l'adresse, les heures, les températures — et, pour trouver
l'adresse, il envoyait à OpenStreetMap la position de chaque recharge hors du domicile, même avec la
recherche d'adresses désactivée. Les deux s'arrêtent : la note est la vôtre, comme celle des trajets
depuis la 4.13.0, et les notes écrites avant restent telles quelles. Les heures sont dans l'en-tête de la
recharge, les températures sur son graphique et l'adresse sur sa ligne 📍. Une recharge qui n'y a pas
encore d'adresse, une plus ancienne par exemple, a **🧭** à côté de 📍 : il interroge tout de suite le
service choisi dans *Paramètres → Recherche d'adresses*, même interrupteur désactivé, et redessine la
ligne ; quand aucune adresse n'arrive, une ligne en dessous dit pourquoi. *Rédiger la note
automatiquement* disparaît de cette carte. Le 🧭 d'un trajet dit lui aussi pourquoi aucune adresse
n'est venue : le service n'a rien à cet endroit, ou comment la demande a échoué. Par @arekm (#406).

**Mate dans Home Assistant depuis une installation Docker.** Avec hass_ingress dans son mode par défaut
`ingress`, mettez dans `MATE_FRAME_ANCESTORS` l'adresse avec laquelle vous ouvrez Home Assistant. Le
README explique désormais ce que fait un mot de passe de Mate dans un cadre (#407).

### Nouveautés de la version 4.13.1

**Chaque recharge montre où elle a eu lieu.** À côté de 📍, une recharge affiche la borne suivie de son
adresse ; sans borne, votre lieu de recharge à cet endroit, avec « (lieu de recharge) », ou l'adresse —
une recharge à domicile comprise. Les adresses viennent de la même recherche que celles des trajets : une
recharge là où un trajet s'est déjà terminé ne coûte aucune requête ; l'interrupteur de *Paramètres →
Recherche d'adresses*, désormais appelé **Rechercher les adresses des trajets et des recharges**, couvre
les deux. Les recharges de plus de trois jours ne sont pas recherchées d'elles-mêmes. La recherche dans
Recharges et dans Événements trouve une recharge par son adresse, sa ville ou son code postal, et le CSV
des recharges gagne `place` et `address`. Un trajet fusionné dont le dernier morceau s'est terminé dans
les trois derniers jours voit désormais son départ recherché même si le premier morceau s'est terminé
avant. Par @arekm (#405).

### Nouveautés de la version 4.13.0

**Les trajets montrent d'où ils sont partis et où ils sont arrivés.** La ligne d'un trajet indique
« A → B », le *Résumé du trajet* sur sa page nomme les deux extrémités, de même que les lignes de début
et de fin du trajet dans Événements. Une extrémité située dans l'un de vos lieux de recharge affiche son
nom suivi de « (lieu de recharge) » ; ailleurs, c'est l'adresse. Mate recherche les adresses peu après
la fin d'un trajet, avec le service choisi dans *Paramètres → Recherche d'adresses* ; le nouvel
interrupteur **Rechercher le départ et l'arrivée des trajets** la désactive, et après la mise à jour il
démarre comme l'était **Rédiger la note automatiquement**. Les trajets de plus de trois jours ne sont
pas recherchés d'eux-mêmes : la 🧭 à côté d'une adresse manquante dans le *Résumé du trajet* recherche
ce trajet tout de suite. La recherche trouve un trajet par l'une ou l'autre extrémité, et le CSV des
trajets gagne `start_place` et `end_place`. Mate n'écrit plus la note d'un trajet tout seul —
**Rédiger la note automatiquement** ne concerne plus que les recharges — et les notes écrites avant
restent telles quelles. Par @arekm (#404).

### Nouveautés de la version 4.12.1

**Recharger la page garde le mois que vous regardez.** Dans les calendriers Trajets, Recharges,
Wallbox et Pleins, le mois à l'écran va dans l'adresse de la page (par exemple `?month=2026-09`) : un
rechargement — le vôtre, ou celui que la page fait toute seule — revient sur ce mois, avec le jour ou la
période que vous aviez ouverts ; avant, il revenait toujours au mois en cours. Le bouton Retour du
navigateur, après l'ouverture d'un trajet, fait de même. **Revenir à aujourd'hui** retire le mois de
l'adresse. Quand une recharge se termine, la page Recharges se recharge toute seule et reste désormais
sur le mois que vous regardez : la nouvelle recharge est dans le mois en cours, à un clic sur **Revenir
à aujourd'hui**. Dans Pleins, ajouter ou supprimer un plein redessine le mois à l'écran, et non plus le
mois en cours. Par @arekm (#403).

### Nouveautés de la version 4.12.0

**Plusieurs jours à la fois dans le calendrier des Trajets.** Une semaine, un week-end ou des vacances
s'ouvrent d'un seul geste : sur un ordinateur, **Maj+clic** sur un second jour, ou **glisser** la souris
sur les jours ; sur un téléphone, **appui long** sur un jour — un contour en pointillés le marque — puis
**toucher** le dernier. Le tiroir s'ouvre avec un en-tête pour toute la période — batterie, temps de
conduite, kilomètres et les autres chiffres d'un jour — et en dessous chaque jour avec des trajets, du
plus récent au plus ancien, avec son propre en-tête. La période reste dans le mois affiché. La date
d'un jour sous la période ouvre ce jour seul, avec son bouton 🔗 pour fusionner les trajets, qu'une
période n'a pas. Les autres calendriers ouvrent toujours un jour à la fois. Une ligne sous le
calendrier des Trajets rappelle les trois gestes. Par @arekm (#402).

Si la voiture a chargé entre le premier et le dernier trajet — sur quelques jours, c'est presque
toujours le cas —, la batterie de la période se lit comme celle d'un jour avec une recharge : ce que les
trajets ont consommé et ce que les recharges ont ajouté, et chacun des deux chiffres dit ce qu'il compte
quand vous le survolez ou le touchez. Le chiffre de la période peut donc différer de la somme de ceux
de ses jours : un jour sans recharge va de sa première lecture à sa dernière, et compte aussi ce que la
voiture a perdu à l'arrêt entre ses trajets.

**Le tiroir affiche le dernier jour choisi.** Deux jours choisis coup sur coup envoyaient deux requêtes
en parallèle, et une réponse lente pour le premier pouvait remplir le tiroir sous le contour du second
— dans les quatre calendriers. Désormais, un nouveau choix remplace la requête encore en cours, et la
bande **Réessayer** d'un jour qui n'a pas pu être chargé disparaît dès que vous en demandez un autre.
Par @arekm (#402).

### Nouveautés de la version 4.11.2

**Le pare-soleil porte le nom de l'application officielle dans toutes les langues.** Les pages
l'appelaient « Toit panoramique » sur les tuiles Véhicule et Commandes, et « store » dans les
confirmations et les Événements. En français, c'est désormais le **Pare-soleil** partout : les tuiles,
les confirmations (« Ouvrir le pare-soleil ? ») et les Événements (« Pare-soleil ouvert à 40 % »). Les
autres langues prennent elles aussi les noms de l'application (#391). Rien ne change dans Home
Assistant.

### Nouveautés de la version 4.11.1

**En italien, le store s'appelle « Parasole ».** Les pages en italien le nommaient de trois façons :
« Tetto panoramico » sur les tuiles Véhicule et Commandes, « tendina » dans les Événements et les
confirmations, et « parasole » dans l'avis affiché pendant la conduite. Elles disent désormais
« Parasole » partout, le nom que lui donne l'application officielle. Rien ne change en français ni
dans Home Assistant.

### Nouveautés de la version 4.11.0

**La T03 retrouve ses vitres dans Commandes.** Depuis la 4.0.0, Mate cherchait le code des vitres que
déclarent la B10 et la C10, et une T03 en déclare un autre : sur une T03, la tuile **Vitres** de
Commandes cachait son bouton **Ouvrir** / **Fermer**, et le curseur restant répondait *« Command not
sent »*. L'un ou l'autre code suffit désormais, et une T03 reçoit la position sur sa propre échelle de
0 à 100. Pas encore essayé sur une T03 (#400). Là où c'est la voiture elle-même qui n'autorise pas les
vitres, le curseur disparaît maintenant avec le bouton.

**Mate démarre sur un dossier partagé de NAS.** Depuis la 4.0.0, un dossier de données qui ne garde
pas les permissions des fichiers — ce que peut être le dossier partagé d'un NAS avec ses propres règles
d'accès — arrêtait Mate au démarrage avec *« Private directory permissions required »*. Mate démarre
maintenant, et écrit une fois dans son journal que ce sont les permissions de ce dossier qui décident
qui peut lire les fichiers du compte. Sur un disque ordinaire, un dossier de données ouvert à tous est
toujours refusé (#401).

**Le store en pourcentage.** La tuile du toit sur la page Véhicule et celle du store dans Commandes
disent de combien le store est ouvert ; arrêté à mi-course, la tuile de Commandes propose à la fois
**Ouvrir** et **Fermer**, les deux positions que la voiture exécute. La page Événements indique où il
s'est arrêté, et Home Assistant reçoit un capteur **Sunshade Position** en %. Par @arekm (#391).

**Un court trajet que le cloud lit à 0,0 kWh garde ce chiffre.** Mate prenait cette réponse pour une
absence, redemandait pendant six heures et laissait le trajet sans énergie. Si la batterie affichait la
même valeur aux deux extrémités, le trajet garde maintenant 0,0 kWh et compte dans les moyennes ; sur
un trajet où la batterie a baissé, ou n'a pas été lue, un zéro reste une non-réponse. Par @arekm (#394).

**Les ⓘ s'ouvrent au toucher.** Les ⓘ à côté de la température extérieure dans l'Aperçu et à côté du
courant maximal de la Wallbox s'ouvrent maintenant au toucher, aussi dans l'application Home Assistant,
et un nouveau ⓘ à côté de **READY** dit ce que signifie cet état. Par @arekm (#399).

**Le paquet de support dit ce que votre compte peut faire avec la voiture** : ses droits, et si la
voiture est partagée avec vous, à côté de ce que la voiture déclare — une commande peut être refusée
pour l'une ou l'autre raison.

### Nouveautés de la version 4.10.0

**La batterie et le temps de conduite du jour dans Trajets.** Ouvrez un jour dans le calendrier des
Trajets : son en-tête indique désormais la batterie consommée par les trajets du jour,
*84,4% → 51,6% (−32,8%)* du premier trajet au dernier — ou, si la voiture a chargé entre-temps, ce que
les trajets ont consommé et ce que les recharges ont ajouté, *−45,3%* et *⚡ +40,2%* — ainsi que le temps
de conduite de la journée, sans les trajets reconstruits, comme le fait Statistiques. S'il manque une
lecture, la batterie n'apparaît pas au lieu d'être devinée. Chaque chiffre de l'en-tête du jour et de
la bande du mois dit ce qu'il est quand on le survole ou qu'on le touche. La ligne de chaque trajet
affiche sa variation de batterie, *84,4→51,6% (−32,8%)*, aussi sur un téléphone, où les heures du
trajet ne sont plus écrasées. Par @arekm (#392).

**« Rétablir l'estimation » seulement là où il y en a une.** Sur la page d'un trajet, le bouton
apparaissait aussi sur des trajets sans estimation mise de côté, où il demandait une confirmation puis
ne changeait rien. Il n'apparaît plus que là où il peut rétablir une estimation. Par @arekm (#396).

**La programmation de recharge attend la réponse de la voiture.** Enregistrer une programmation de
recharge, ou envoyer une destination au navigateur, attend désormais que la voiture dise l'avoir
exécutée, pendant le temps que le cloud lui accorde — sur une B10, 30 s quand la voiture dort et 5 s
quand elle est réveillée. « Programmation enregistrée » veut dire que la voiture l'a prise ; si la
voiture reste muette, l'avis **ambre** indique qu'elle n'a pas confirmé à temps, et Mate garde les
horaires qu'il avait. Chaque commande écrit désormais une ligne dans le journal : ce qu'elle a envoyé,
sans l'adresse ni les coordonnées d'une destination, et ce que le cloud a répondu (#395).

### Nouveautés de la version 4.9.2

**Une fin dit que son temps est venu après l'état précédent.** Sur la page Événements,
« Verrouillée · 4 min » se lisait comme une voiture verrouillée depuis quatre minutes, alors que ces
minutes étaient le temps pendant lequel elle était restée déverrouillée. On lit désormais
« Verrouillée · après 4 min ». La fin d'un trajet et d'une recharge garde son chiffre, qui est la
durée du trajet ou de la recharge.

**La ligne à laquelle vous revenez arrive à l'écran, même sur un téléphone lent.** En revenant d'un
trajet avec la carte affichée, un téléphone qui dessine lentement pouvait laisser cette ligne sous
l'écran.

**La page Événements ne lit plus que les jours qu'elle affiche**, et en parcourant une longue liste
elle ne la recompose plus pour chaque morceau : chaque morceau suivant arrive tout de suite. Sur un
Raspberry Pi, la lecture de l'historique au premier démarrage est aussi plus légère, et avec une
conservation du GPS réglée, un trajet encore ouvert garde ses événements comme il garde ses
positions.

### Nouveautés de la version 4.9.1

**La liste Événements ne glisse plus sous vos yeux.** En parcourant une longue période,
les en-têtes d'heure et de jour situés au-dessus changeaient de hauteur à mesure que le navigateur
les rattrapait, et ce que vous lisiez se décalait de quelques pixels — jusqu'à 25 d'un coup. Les
en-têtes d'heure et de jour annoncent désormais la hauteur qu'ils prendront réellement : ils ne
décalent plus ce que vous lisez.

### Nouveautés de la version 4.9.0

**Un branchement, une recharge.** Vous branchez le soir, vous débranchez le matin, et la page
Recharges affichait quatre sessions. C'est la voiture qui les découpe : elle déclare le câble retiré
à l'instant où le courant s'arrête, ce qui est exactement l'allure, vue de l'intérieur de la
voiture, d'une wallbox qui équilibre la charge, d'un chargeur qui suit le soleil ou d'un réseau qui
rationne la puissance. Les morceaux sont désormais réunis d'eux-mêmes, quand la pause fait moins de
six minutes et que rien d'autre n'a changé — la même jonction que réalise le bouton **Joindre à la
précédente**, avec toutes ses vérifications. Rien n'est réécrit : **Séparer** rend les morceaux
exactement comme la voiture les a rapportés, et une recharge que vous avez séparée n'est jamais
rejointe. Au premier démarrage, les nuits déjà présentes dans votre base reviennent ensemble elles
aussi.

**L'énergie d'un trajet ne peut plus valoir le double de ce que la batterie a perdu.** Un trajet de
7 km affichait 41,4 kWh/100km sur le graphique de consommation, parce que le chiffre du cloud valait
2,90 kWh là où la batterie avait perdu 1,07. Mate refusait déjà un chiffre au-delà du double de la
batterie, mais seulement s'il dépassait aussi 60 kWh/100km. Quand le niveau de charge a baissé d'un
point entier ou plus — une vraie mesure, pas deux ou trois dixièmes d'arrondi — le double de la
batterie suffit désormais à lui seul. Les trajets déjà convertis reviennent à l'estimation par la
batterie au premier démarrage.

**Les kilomètres mesurés hors contact disent combien d'entre eux sont revenus.** Les trajets que
l'historique Leapmotor rend pour une période de silence apparaissent maintenant à côté de ce
chiffre, dans les Statistiques et sur le mois du calendrier des Trajets. Ils n'en sont pas
soustraits : ces kilomètres ont bien été parcourus hors contact, et le silence ne se partage
toujours pas entre la fin d'un trajet, un arrêt et le début d'un autre.

**Le réglage de capacité dit pourquoi les kilowattheures de l'application officielle sont plus
élevés.** L'application officielle compte tout le pack, tampon compris ; Mate compte la partie
utilisable. La même énergie, mesurée sur un 100 % différent.

### Nouveautés de la version 4.8.0

**Une page Événements raconte, minute par minute, ce qu'a fait la voiture.** Verrouillée,
déverrouillée, portes, vitres, câble, climatisation, READY, trajets, charges et les commandes que
vous avez envoyées — un début et une fin sont deux lignes reliées par un trait de la couleur du
groupe, si bien que ce qui s'est passé en même temps, et pendant combien de temps, se voit d'un coup
d'œil. Une carte à côté de la liste dit où ; les filtres par mot, groupe et type vivent dans
l'adresse, donc un lien ou un rechargement les garde. Les événements sont dérivés des positions que
Mate enregistre déjà : sur une installation existante, le premier démarrage relit tout l'historique,
une tranche par relevé, et la page dit où elle en est. Merci à **@arekm**, qui l'a écrite.

**Un trajet se termine quand la voiture se termine.** Aller chercher quelqu'un — sans éteindre,
juste P et une attente — clôturait le trajet après une minute et en ouvrait un second au redémarrage.
Le trajet se termine désormais sur le relevé qui montre la voiture **éteinte** : attendre en P avec
la voiture allumée est un arrêt à l'intérieur du trajet, comme un feu rouge. Une course est un seul
trajet, et la consommation officielle que le cloud mesure de l'allumage à l'extinction lui appartient
tout entière.

**Une panne que Mate a reportée ne cache plus la vraie.** Mate garde une minute entre deux
connexions, et le relevé qui tombait dans cette minute indiquait « Login temporarily deferred after a
recent attempt » — des mots sur notre propre minuterie, qui prenaient la place de la panne qui tient
réellement le cloud à distance.

### Nouveautés de la version 4.7.18

**La restauration d'une sauvegarde fonctionne sous Windows.** Sur MateDesktop pour Windows, la
restauration d'une sauvegarde de la base répondait une erreur, parce que le fichier ne pouvait pas
être remplacé pendant que Mate le gardait ouvert. La sauvegarde entre maintenant dans la base en
service ; rien d'autre ne change.

**Une panne vers le cloud dit pourquoi.** Là où le journal, la page de configuration et le paquet
de diagnostic disaient seulement « Cloud transport failed » ou « stage=transport », ils ajoutent
maintenant un mot : « dns_failure », « timeout », « connection_refused », « certificate_rejected »,
etc.

**Mettre à jour une installation Docker :** le manuel ne suggère plus Watchtower, qui a été archivé.
Téléchargez l'image et recréez le conteneur.

### Nouveautés de la version 4.7.17

**L'Aperçu affiche le câble pendant que la wallbox le retient.** Une wallbox programmée prend le câble et
ne donne pas de courant avant l'ouverture de sa plage ; l'Aperçu n'affichait alors aucun câble. Il le lit
maintenant aussi depuis la prise AC de la voiture : l'étiquette au-dessus de la voiture indique « Câble
connecté (Pas en charge) », ou « (Charge terminée) », et le mot sous la voiture indique « Stationné ». Par @arekm.

### Nouveautés de la version 4.7.16

**Une écriture qui trouve la base de données occupée ne bloque plus toutes les suivantes.** Une écriture
qui avait trop attendu la base laissait sa transaction ouverte, et dès lors chaque écriture échouait avec
« database is locked » jusqu'au redémarrage du conteneur : 17 heures perdues sur une installation. Chaque
cycle de lecture termine maintenant cette transaction en premier, et le dit dans le journal.

**Une T03 relit sa programmation de recharge.** Après l'enregistrement, la page Recharges affichait
« Aucune programmation », parce que la configuration de la T03 ne la contient pas. Mate la lit maintenant
là où la bibliothèque précédente la lisait, seulement pour une voiture dont la configuration ne dit pas
si la programmation est active ni quand elle commence.

**Rapport s'appelle Rapports**, dans le menu et sur la page, comme toutes les autres entrées du menu.

### Nouveautés de la version 4.7.15

**Une T03 enregistre de nouveau sa programmation de recharge.** Depuis la 4.7.7, la page Recharges
refusait d'enregistrer la programmation de recharge d'une T03 ou de régler sa limite de charge
(« complete current charging configuration is required »). Mate complète maintenant ce que la T03 ne
transmet pas, comme le faisait la bibliothèque précédente.

### Nouveautés de la version 4.7.14

**Le graphique de la recharge en cours, en direct.** Pendant que la voiture charge, la page Recharges
affiche parmi les cartes du haut le graphique *📈 Données de la recharge* de cette recharge, qui
s'allonge à chaque relevé. À la maison, il trace la ligne de la wallbox à côté de celle de la voiture ;
une pause câble branché vaut 0 kW. Quand les relevés s'arrêtent, LIVE laisse place à l'âge du dernier.
Par @arekm.

**Le Rapport mensuel s'appelle maintenant Rapport**, dans le menu et sur la page. Rien d'autre ne change.

### Nouveautés de la version 4.7.13

**Une T03 reçoit de nouveau les commandes.** Depuis la 4.7.7, aucune commande n'arrivait à une T03 ;
avec la 4.7.12, chacune se terminait par « signal ». Avant une commande, Mate vérifie le dernier relevé
de la voiture, et celui d'une T03, il le cherchait au mauvais endroit.

**Une charge manquante n'est pas 0 %.** *Actualiser* enregistrait à 0 % un relevé sans niveau de
charge. Il n'enregistre plus rien, comme le poller, et les positions déjà enregistrées ainsi sont
supprimées une seule fois, au premier démarrage.

### Nouveautés de la version 4.7.12

**Une T03 affiche ses relevés.** Avec la 4.7.11, une T03 était de nouveau lue, mais Mate affichait 0 %,
0 km et 0 °C : le cloud répond à une T03 avec des champs nommés, et la 4.7.11 les lisait comme des
champs numérotés. Ils sont maintenant lus par leur nom, et les positions enregistrées à 0 % sont
supprimées une seule fois, au premier démarrage.

**Le paquet de diagnostic écarte aussi les coordonnées nommées.** Si vous avez publié un paquet pris sur
une T03 avec la 4.7.11, il contient la position de votre voiture : supprimez-le.

### Nouveautés de la version 4.7.11

**Une T03 est de nouveau lue.** Depuis la 4.7.7, une T03 recevait du cloud « No data found » à chaque
relevé, et Mate n'enregistrait rien. Mate demande maintenant une voiture qu'il n'a jamais lue sous le
modèle avec lequel le cloud la liste, puis à l'adresse qu'utilisait l'ancienne bibliothèque ; la voie
qui répond est gardée pour cette voiture. Les voitures déjà lues le sont exactement comme avant.

**Données de la recharge.** Sous chaque recharge, *📈 Données de la recharge* ouvre un graphique en
bandes comme celui d'un trajet : la puissance avec les minutes qu'il restait selon la voiture, le
niveau de charge et les températures — celle de la cellule la plus froide et, si elle est activée,
celle de l'air extérieur.

### Nouveautés de la version 4.7.10

**Une C10 à prolongateur d'autonomie affiche de nouveau son courant et sa puissance de recharge.**
Depuis la 4.0.0, pendant une recharge AC d'une C10 à prolongateur d'autonomie, Mate écartait le
courant de la batterie et la puissance calculée à partir de lui : Home Assistant affichait *Charge
Current* et *Charge Power* comme inconnus, et la puissance maximale de chaque recharge valait 0,0 kW.
Le capteur de la voiture mesure bien, et les deux reviennent. Les recharges enregistrées avant cette
mise à jour gardent 0,0 kW : leur courant n'avait pas été conservé.

### Nouveautés de la version 4.7.9

**Les mois précédents des trajets, depuis le cloud Leapmotor.** Dans **Paramètres → Historique des
trajets du cloud**, avec **Importer les trajets du cloud Leapmotor** activé, le nouveau menu
**Importer aussi les mois précédents, à partir de** liste les mois de septembre 2026 au mois dernier.
On choisit une seule fois : Mate télécharge ce mois et tous les suivants, une seule fois chacun, et
les mois qui se terminent s'ajoutent d'eux-mêmes. La ligne sous le menu indique ce que le choix
ajoute. Le cloud Leapmotor n'a aucun trajet individuel avant septembre 2026.

**La santé de la batterie s'ouvre plus vite**, tout comme le graphique de puissance d'une recharge
([#363](https://github.com/ProtossBlaster/leapmotor-mate/pull/363), par @hubcasale) : mesuré sur
quatre mois d'historique, d'environ 1,4 s à 0,05 s.

### Nouveautés de la version 4.7.8

**Une nouvelle installation démarre proprement.** Au premier démarrage, avec un dossier de données
vide, les deux processus de Mate pouvaient ouvrir la nouvelle base au même instant et celui qui
enregistre s'arrêtait sur « database is locked ». Il attend désormais les quelques millisecondes dont
l'autre a besoin. Les installations existantes ne l'ont jamais rencontré.

### Nouveautés de la version 4.7.7

**Rien à télécharger pour configurer Mate.** Le certificat de l'application Leapmotor dont Mate a
besoin pour se connecter — identique pour tout le monde, il identifie l'application et non vous — est
désormais fourni avec Mate et s'installe tout seul au premier démarrage. L'assistant passe directement
à votre compte : l'étape du certificat et son lien ont disparu. Une installation qui possède déjà le
certificat le garde ; un certificat envoyé dans l'ancien format d'export, avec des lignes d'attributs
en tête, est réécrit comme la copie que Mate embarque — c'est le même certificat — et les fichiers
précédents restent dans un dossier de sauvegarde à côté des données.

**Mate ne fonctionne plus qu'avec son propre client cloud.** Le client est celui de Mate depuis la
4.0, mais une installation dont la première vérification n'avait jamais abouti était remise sur la
bibliothèque tierce que Mate utilisait auparavant. Cette bibliothèque et ce repli ont disparu : chaque
installation utilise le client de Mate. Celle qui était encore sur l'ancienne bibliothèque se connecte
une fois avec le nouveau client au premier démarrage. Dans le paquet de diagnostic, la ligne
`Cloud client` indique `independent (mate-api)` pour tout le monde.

**Une C10 n'affiche plus 0 km à côté d'une batterie pleine.** En s'endormant, la C10 envoie son
autonomie à 0 alors que la batterie est encore chargée, et l'aperçu affichait « 100 % · 0 km ». Mate ne
prend plus ce zéro pour une mesure : l'aperçu garde la dernière autonomie transmise par la voiture, et
Home Assistant garde sa dernière valeur. Sous 5 % de charge un zéro compte encore, car une batterie
vide peut le signifier.

**La carte des coûts compte une recharge fusionnée une seule fois.** Dans les statistiques, la carte du
coût aux 100 km disait qu'il manquait le prix d'une recharge alors qu'il s'agissait de l'une des deux
lignes que vous aviez fusionnées. Elle compte désormais les recharges comme la page Recharges les
affiche ; les euros et les kWh ne changent pas.

### Nouveautés de la version 4.7.6

**Un trajet se termine désormais quand vous éteignez la voiture.** Mate déclare un trajet terminé
lorsque la voiture est restée en P environ une minute, et il inscrivait cette minute *entière* dans le
trajet. La fin — heure, niveau de charge, compteur, position et carburant — provient maintenant de la
première lecture de cet arrêt qui montre la voiture **éteinte**. Sur quatre mois d'historique d'un
propriétaire, cela a déplacé la fin de 183 trajets, de 7 à 54 secondes (42 en moyenne). Cela se voit
sur les trajets courts : un saut de 1 km qui affichait 2,9 minutes à 21 km/h affiche maintenant
2,2 minutes à 27 km/h. Kilomètres, kWh et consommation ne changent pas.

Si vous descendez ouvrir un portail et remontez pour faire la marche arrière dans la place, cela reste
un seul trajet. Une voiture laissée allumée en P, ou qui ne dit pas si elle est allumée, conserve la
fin que Mate écrivait avant.
⚠️ **Les trajets déjà enregistrés ne changent pas** — cela s'applique à partir de cette version.

ℹ️ Sur un trajet d'un ou deux kilomètres, le cloud donne parfois son énergie à 0,0 kWh, et Mate
préfère le chiffre de la voiture à sa propre estimation. Quelques trajets très courts peuvent donc
afficher `0,00 kWh/100 km` là où ils montraient avant une estimation de quelques centièmes.

**La page Recharges s'ouvre immédiatement.** Ouvrir les Recharges, ou un jour de leur calendrier,
lisait tout le journal des positions pour chaque recharge de la page. Sur une base de 381 076 lignes de
position, elle est passée de **880 ms à 1 ms**, avec les mêmes chiffres à l'écran.

**Une recharge fusionnée peut recevoir son lieu directement.** Avant, il fallait la séparer, attribuer
le lieu et la refusionner ; maintenant le lieu s'applique à tout le groupe. Fusionner et séparer ne
rechargent plus toute la page et ne perdent plus le jour que vous consultiez.

### Nouveautés de la version 4.7.5

Deux changements, trouvés tous les deux dans un même paquet de diagnostic envoyé par un utilisateur.

**Mate connaît désormais la B03X.** Le cloud Leapmotor transmet le nom de projet *chinois* d'une
voiture : le crossover vendu en Europe sous le nom de B03X arrive donc comme `A10`, et Mate n'avait
aucune entrée pour lui. Sa batterie retombait sur le chiffre utilisé pour une voiture inconnue de
Mate, 65,0 kWh, que la B03X n'a jamais eue ; et l'assistant ne proposait aucune variante, si bien que
le premier propriétaire arrivé a saisi un nombre à la main. Il a saisi 53,0, le chiffre de la fiche
technique — la capacité **nominale** — alors que ce champ attend la capacité **utile**, l'énergie que
la voiture laisse réellement prélever. L'assistant propose maintenant les deux batteries de la B03X :
**39,0 kWh** (nominale 39,8, 292 km WLTP) et **52,0 kWh** (nominale 53,0, 382 km).

⚠️ **Si vous avez déjà saisi une capacité, Mate n'y touche pas** — il n'écrase jamais un nombre que
vous avez choisi. Une B03X réglée sur 53,0 affiche environ 2 % de moins sur chaque chiffre d'énergie ;
mettez-la à 52,0 dans **Paramètres → Batterie** et elle est juste à partir de là.

**La B03 n'est pas la B03X.** Un caractère les sépare et ce sont deux voitures différentes : la B03
est la berline compacte, environ 10 cm plus courte. Elle n'est pas encore dans Mate, volontairement —
elle n'est pas en vente et les chiffres de sa batterie ne sont publiés nulle part. Deux choses que la
B03X n'a pas non plus : un programme d'entretien validé, et une échelle d'ouverture des vitres
mesurée, donc le pourcentage des vitres peut être faux.

**Si vous envoyez un paquet de diagnostic, il indique maintenant pourquoi votre installation utilise
encore l'ancien client cloud** — l'état, la raison et la date du dernier essai de bascule. L'identité
de votre compte continue de ne jamais figurer dans un paquet.

### Nouveautés de la version 4.7.4

Trois changements venus d'un contributeur. Deux portent sur Mate qui demande moins ; le troisième sur
un signal qui, lorsque la voiture ne l'envoyait pas, était noté comme si elle avait répondu.

**Mate cesse de redemander la température extérieure quand le service météo refuse.** La lecture
vient d'un service gratuit avec un quota quotidien. Une requête échouée ne laissait rien derrière
elle, donc le relevé suivant redemandait, et tous les suivants aussi — un jour où le quota était
épuisé, cela faisait 432 refus en moins de quatre heures. Une requête échouée attend maintenant vingt
minutes, exactement la durée pendant laquelle une bonne lecture est déjà jugée valable ; mesuré sur
quatre heures de requêtes refusées, 480 avant et 12 maintenant. Si la toute première requête après un
démarrage échoue, vous restez vingt minutes sans température extérieure ; une lecture déjà obtenue est
conservée, comme avant.

**Un READY que la voiture n'a pas envoyé n'est plus noté comme « éteinte ».** READY dit si la voiture
est allumée, et Mate s'en sert pour savoir si deux trajets appartiennent à une même mise en route —
ce qui décide quand il propose de fusionner deux trajets. Une trame peut arriver sans, et cette
absence était enregistrée comme un zéro. Un arrêt en P pendant lequel la voiture n'a pas dit si elle
était allumée gardait deux trajets dans une même mise en route, quelle qu'en soit la durée ; cela se
comporte maintenant exactement comme un arrêt visible, et quelques secondes en P pour changer un mode
de conduite laissent le trajet entier. La carte d'état affiche un tiret pour une valeur que la voiture
n'a jamais envoyée. Rien ne change pour une voiture qui rapporte READY : tout l'historique réel se
reconstruit à l'identique.

Également dans cette version, invisible depuis votre installation : la suite de tests de Mate
n'appelle plus l'extérieur. Elle résolvait 187 adresses externes à chaque exécution, assez pour que
deux exécutions en une heure épuisent le quota horaire accordé par GitHub à une adresse — et une
installation partageant cette adresse voyait ensuite son propre contrôle de mise à jour refusé.

### Nouveautés de la version 4.7.3

Deux changements, tous deux venus de personnes qui utilisent Mate, et l'un des deux corrige une chose
que ce projet avait dite à tort en public.

**Mate cesse de demander au cloud de se connecter toutes les deux heures.** La version 4.4.0 lui
avait appris à renouveler une session au lieu d'en racheter une par une connexion, et annonçait
environ une connexion par semaine. Ce n'était pas le cas : le renouvellement ne servait que lorsque
le cloud refusait un jeton en cours de requête, donc une session qui expirait normalement coûtait
quand même une connexion — mesuré sur une installation réelle, une toutes les 119 minutes, douze par
jour, alors que le billet de renouvellement enregistré à côté restait valable une semaine. Ce cloud
rationne les connexions, et une connexion refusée est une période où Mate ne reçoit rien du tout :
ni carte, ni durée, ni vitesse. Après la correction, sur la même installation : six renouvellements
d'affilée en une nuit et aucune connexion. Rien à faire de votre côté.

**Un lieu de recharge peut dire quel type de borne il est.** Les lieux avaient été conçus pour une
seconde maison, donc chaque lieu enregistré typait ses recharges en Maison — y compris une borne au
travail ou une borne municipale gratuite. Un lieu porte maintenant son propre type (Maison, AC, DC,
HPC ou Gratuit), et le type fixe le prix autant que le badge : un lieu typé AC à 0,45 facture 10 kWh
à 4,50, et un lieu typé Gratuit ne coûte rien quel que soit le tarif qui y était resté. Les lieux que
vous avez déjà lisent Maison, exactement comme avant. Attribuer un lieu à une recharge ne recharge
plus toute la page, donc le jour que vous aviez ouvert dans Recharges reste ouvert.

### Nouveautés de la version 4.7.2

Neuf choses que Mate savait déjà et n'utilisait pas.

**Les kilomètres parcourus pendant que Mate ne voyait pas la voiture sont conservés.** Si le
compteur a bougé pendant que Mate était hors de contact, ce saut est la seule trace du trajet — et
il était perdu dans deux cas : quand la lecture de retour ne portait pas de compteur du tout, et
quand vous branchiez dès votre arrivée. Les deux sont désormais reconstruits. Si une recharge se
trouve entre les deux lectures, les kilomètres sont conservés sans chiffre d'énergie : l'écart de
batterie de part et d'autre d'une recharge n'est pas ce que le trajet a consommé.

**Une lecture que la voiture n'a pas envoyée n'est plus enregistrée comme un zéro.** Une vitesse
absente et un arrêt mesuré étaient identiques dans l'historique ; un compteur absent et un compteur
immobile aussi.

**Un trajet interrompu par un changement d'heure se termine là où il s'est vraiment terminé.** Si
l'horloge de votre machine recule en cours de route — une correction NTP, un Raspberry Pi qui se
réveille — le trajet était clos sur la mauvaise lecture, en y prenant aussi son compteur et son SoC
de fin.

**Une recharge que la voiture cesse de déclarer reste tracée.** Si vous baissez la wallbox en pleine
session et que la voiture cesse de déclarer la recharge sous son courant de détection, le graphique
de puissance s'arrêtait à cette minute alors que la recharge durait encore des heures. Le graphique,
la comparaison wallbox, le découpage horaire et le coût en tarif dynamique lisent désormais toute la
session. Vos kilowattheures et vos totaux n'ont jamais été touchés.

**Les libellés ne débordent plus sur leurs valeurs** dans les langues à mots longs — l'espagnol
surtout, sur la carte Résumé.

**Une installation restée sur l'ancien client cloud réessaie.** Ce choix avait été fait une seule
fois, plusieurs versions plus tôt, et une vérification simplement expirée ou tombée sur une base
occupée était conservée comme si c'était une réponse.

**Le €/kWh d'une recharge dit maintenant par quels kilowattheures il divise** — ceux délivrés par la
borne, ou ceux arrivés dans la batterie. Les deux chiffres étaient justes ; il manquait le mot.

**Une programmation de recharge que votre voiture refusait passe désormais.** Si la voiture publie
avec une valeur inattendue l'un des réglages que Mate lit et réécrit tels quels, enregistrer la
programmation — ou changer la limite de SoC — échouait entièrement. Ces réglages sont ceux de la
voiture, pas ceux de Mate : ce qu'elle dit lui revient inchangé.

### Nouveautés de la version 4.7.1

Rien de neuf à l'écran : cinq endroits où Mate s'arrêtait avant la fin de ce qu'il faisait.

**Une coupure ne laisse plus un trajet enregistré à moitié.** Si Mate perd le cloud en cours de route
et que la voiture est garée ou en charge quand la liaison revient dans la demi-heure, le trajet se
termine là et garde les kilomètres parcourus pendant le trou. Après un silence plus long, il se
termine sur la dernière chose que la voiture a dite, et les kilomètres suivants sont traités comme
tous ceux parcourus hors de portée. Avant, le trajet restait simplement ouvert jusqu'au redémarrage
du collecteur, et le trajet suivant en ouvrait un deuxième à côté. Les trajets laissés ouverts par
une version précédente sont rangés au relevé suivant. ⚠️ Si vous avez réglé une **conservation du
GPS**, les points d'un trajet encore en cours sont désormais gardés jusqu'à sa fin, car sa fin se lit
dedans.

**Le graphique de puissance d'une charge que vous avez fusionnée dessine maintenant toute la
session.** Baisser la puissance de la wallbox au milieu de la nuit arrêtait le graphique à cet
instant, alors que la session continuait pendant des heures. Les kilowattheures et le coût ont
toujours été justes : seul le dessin s'arrêtait.

**Deux messages en disent plus.** Une programmation de charge que Mate refuse d'envoyer nomme
maintenant le réglage fautif et la valeur publiée par votre voiture, au lieu d'une phrase unique
valable pour trois réglages différents. Et sur une installation en cours de mise à jour, une
collision inoffensive entre les deux moitiés de Mate ne coupe plus le reste de la mise à jour de la
base.

**Toucher le logo en haut de la page vous ramène à l'accueil**, sur téléphone comme sur ordinateur.

### Nouveautés de la version 4.7.0

**Si vous conduisez une Leapmotor à prolongateur d'autonomie, Mate est désormais aussi pour vous.**
Ces modèles ne pouvaient être lus qu'avec la version BetaTester ; leurs pages — la page REEV, le
carburant par trajet et par période et les **packs de batterie REEV de l'assistant de configuration** —
se trouvent maintenant dans le module complémentaire ordinaire et dans l'image Docker ordinaire.

**Le chiffre du carburant est celui de la voiture.** L'historique de Leapmotor conserve, pour chaque
trajet, la quantité d'essence que la voiture déclare avoir brûlée : c'est le nombre affiché par
l'application officielle. Mate le calculait lui-même, à partir du niveau du réservoir aux deux
extrémités du trajet, et sur le seul trajet où les trois ont pu être comparés il ressortait **20,7 %
plus bas** : 3,886 L contre 4,9. C'est désormais le chiffre de la voiture qui l'emporte ; le réservoir
reste le recours pour un trajet dont Leapmotor n'a pas d'enregistrement, et chaque chiffre dit lequel
des deux vous regardez. ⚠️ **Certains anciens trajets se liront différemment après la mise à jour** :
la fenêtre de Leapmotor est d'environ 28 jours, les trajets plus anciens gardent donc la réponse du
réservoir, environ un cinquième plus basse.

**Un trajet qui n'a rien brûlé le dit maintenant.** Un prolongateur d'autonomie roule presque toujours
en électrique, et ces trajets n'affichaient rien du tout — exactement comme un trajet dont Mate n'a pas
pu lire le réservoir. Lorsque le compteur de la voiture lit la même valeur aux deux extrémités, c'est
une mesure, et elle s'affiche désormais `0 L` avec *tout électrique* à côté. Le vide ne veut plus dire
qu'une chose : nous ne savons pas.

**La régénération est de nouveau du freinage.** Sur un prolongateur d'autonomie, le générateur
recharge la batterie pendant que vous roulez, et Mate comptait cela comme de l'énergie récupérée au
freinage — sur le seul trajet mesurable, c'en était 89 %. Il ne le compte plus. Le chiffre reste masqué
sur un prolongateur d'autonomie, comme avant, mais ce qui est enregistré est désormais honnête.

**Un redémarrage n'abîme plus un trajet.** Lorsque Mate redémarre au milieu d'un trajet, ce trajet est
clos ensuite à partir de ce qui avait déjà été enregistré. Il perdait auparavant son compteur
kilométrique d'arrivée, son niveau de réservoir d'arrivée et toute sa régénération, qui affichait
0,00 kWh — **ce dernier point sur les voitures entièrement électriques aussi**. Les trois sont
désormais reconstruits à partir des relevés du trajet lui-même.

Par ailleurs : si votre base de données refuse les écritures — certains partages réseau le font — le
nettoyage quotidien ne réessaie plus à chaque interrogation ; sur l'installation qui l'a signalé, cela
représentait 266 tentatives en quatre heures.

### Nouveautés de la version 4.6.0

À chaque interrogation pendant que vous roulez, Mate lit la puissance qui sort de la batterie, la
température de sa cellule la plus froide, l'estimation d'autonomie et l'air extérieur. Il gardait
tout et ne vous en montrait presque rien. Ces quatre relevés restent maintenant **avec le trajet
lui-même** et figurent sur sa page : **Puissance max** et **Régén. max**, la température de la
batterie et celle de l'extérieur sous forme d'intervalle, de la plus basse à la plus haute du trajet
plutôt qu'en moyenne, et — sous la durée — combien vous en avez passé **en mouvement, à l'arrêt et
sans données**, en minutes entières qui totalisent la durée au-dessus. À côté de la vitesse moyenne
il y a désormais la **médiane** des mêmes relevés, qui sur un trajet moitié autoroute moitié bouchon
en dit plus que la moyenne.

Le graphique sous la carte s'appelle maintenant **Données du trajet** : un graphique en trois bandes
sur un seul axe de temps — vitesse et puissance, SoC et autonomie, altitude et température de la
batterie — avec une seule infobulle pour toutes. Sa légende allume et éteint chaque ligne, et votre
choix reste mémorisé dans ce navigateur.

La **vitesse maximale** est corrigée : là où l'enregistrement que Leapmotor garde de ce trajet lui est
rattaché, le chiffre est celui de la voiture, pas le relevé le plus rapide de Mate. Les relevés de
Mate sont espacés d'environ onze secondes, un pic plus court n'y a donc jamais été — sur 38 trajets le
relevé était sous le chiffre de la voiture sur 37.

⚠️ **Les trajets roulés avant cette version reçoivent ces relevés une seule fois, au démarrage de
Mate**, et seulement depuis les interrogations dont la ligne de position est encore dans la base. Si
vous avez réglé une conservation du GPS, les trajets plus anciens afficheront un tiret : à 7 jours
environ 3 % de leurs points peuvent être remplis, à 30 jours un cinquième, à 90 jours sept dixièmes.
Avec le réglage par défaut — tout garder — tous le sont. Chaque trajet à partir de maintenant a les
relevés quel que soit ce réglage.

### Nouveautés de la version 4.5.5

Cette version retire deux choses et n'en ajoute aucune ; toutes deux concernaient les mises à jour
logicielles de la voiture. La ligne « Mises à jour OTA » de l'aperçu affichait **Aucune** dès que
la boîte de réception du compte ne contenait pas d'avis — et de ta voiture elle n'a jamais rien
su : Leapmotor ne donne les versions qu'au compte qui la possède, et Mate doit tourner sur un
compte avec lequel la voiture est partagée, qui ne reçoit aucun avis du véhicule. Elle affichait
donc « Aucune » pour toujours, et sous cette étiquette « Aucune » se lit comme « tu es à jour ».
⚠️ L'entité **OTA Update Notice** dans Home Assistant part avec elle — sur trois diagnostics elle
a trouvé zéro avis en 44 lectures réussies — donc une automatisation bâtie dessus se retrouvera
sans entité. Rien d'autre ne change, et rien n'est écrit dans tes données.

### Nouveautés de la version 4.5.4

De ce que tu vois, rien ne change dans cette version : elle est pour nous. Depuis la 4.5.3, Mate
conserve l'historique des trajets que tient le cloud de Leapmotor — les mêmes données que
l'application officielle affiche dans son panneau par trajet — et chaque enregistrement indique
l'essence consommée par ce trajet. Sur une voiture à prolongateur d'autonomie, c'est une seconde
donnée, indépendante, à côté de celle que Mate lit déjà sur le compteur de réservoir de la voiture,
et elle restait dans la base de données sans moyen de l'en sortir. Elle voyage désormais dans le
paquet de diagnostic, et le texte de diagnostic dit si cet historique est arrivé et si le champ
carburant est rempli ou plat à zéro. Sur une voiture tout électrique, il est à zéro sur chaque
trajet : c'est la bonne réponse, pas un silence. Rien n'est écrit dans tes données et rien de
nouveau n'est demandé au cloud.

### Nouveautés de la version 4.5.3

Mate est encore plus rapide, et cette fois la raison n'est pas les questions mais le fait de les
poser. Chaque lecture ouvrait une nouvelle connexion à la base de données, ce qui représentait
l'essentiel du coût d'une petite lecture ; il y en a désormais une par fil d'exécution. Et l'estimation
de santé de la batterie lisait chaque trame de chaque charge uniquement pour découvrir que personne
n'était assis dans la voiture avec le chauffage allumé — c'est maintenant une vérification indexée.
Mesuré sur un vrai add-on avec quatre-vingt-dix jours d'historique : Aperçu 0,213 s → 0,048, Batterie
0,129 → 0,012, Charges 0,278 → 0,035, Statistiques 0,489 → 0,163, la santé de la batterie 1,150 →
0,114. Rien de ce que vous voyez n'a changé.

### Nouveautés de la version 4.5.2

Mate est plus rapide, sur toutes les pages. Les pages les plus lentes posaient sans cesse la même question à la base de données — dans quel fuseau horaire afficher une heure, une fois par ligne ; quelle voiture vous regardez, quatre-vingt-sept fois pour dessiner une seule carte ; si la voiture a servi de prise de courant, en lisant une semaine de données — et chacune de ces questions ouvrait sa propre connexion à la base. Elles ne sont posées qu'une fois maintenant. La page Batterie n'attend plus ses deux longs calculs : elle s'affiche, et la santé et la consommation à l'arrêt se remplissent ensuite. Mesuré sur un vrai add-on avec quatre-vingt-dix jours d'historique : Batterie 3,526 s → 0,121 s, Statistiques 2,679 → 0,448, Trajets 1,696 → 0,406, Réglages 1,613 → 0,413. Rien de ce que vous voyez n'a changé.

### Nouveautés de la version 4.5.1

Mate se charge plus vite. Décider quels boutons votre voiture peut afficher lisait la base de données 156 fois par page — une fois par commande, trois réglages chacune, chacune ouvrant sa propre connexion. Elle les lit une seule fois désormais. Sur un add-on qui tourne depuis une carte SD, c'était l'essentiel de l'attente. La carte « Lien cloud » des réglages ne se construit plus à chaque chargement de la page : elle va chercher ses chiffres quand vous l'ouvrez. Et le menu garde sa place — choisir une entrée en bas le renvoyait en haut, et l'entrée que vous veniez d'utiliser se retrouvait hors écran.

### Nouveautés de la version 4.5.0

La page d'accueil dit désormais si ce qu'elle affiche est fiable. À côté du titre, une petite tuile : **Mate → cloud → voiture**, deux points, et un survol (ou un appui) sur chaque mot donne les faits — depuis combien de temps le collecteur tourne, si le cloud le laisse entrer et quand il a répondu pour la dernière fois, quand la voiture a envoyé sa dernière trame et ce qu'elle faisait. Tant que tout va bien, elle n'écrit rien de plus. Quand c'est Mate qui n'arrive plus à lire, la tuile passe au rouge et dit ce que cela implique : l'heure de la dernière trame, la prochaine tentative, l'erreur renvoyée par le cloud et — seulement si le cloud a mis en cause le mot de passe — que c'est le mot de passe qu'il faut vérifier. Jusqu'ici, un cloud qui refusait les connexions d'une installation depuis neuf jours ressemblait exactement à une voiture endormie au garage : « vue il y a 9 h », et rien d'autre.

Home Assistant l'entend aussi. Chaque voiture reçoit un capteur **Data Link** (`sensor.<voiture>_data_link`) qui vaut `fresh`, `no_new_data`, `age_unknown`, `login_refused` ou `fetch_failed`, avec depuis quand, l'erreur et la prochaine tentative en attributs. Il est publié même pendant que Mate patiente après un refus de connexion, et il expire de lui-même au bout de 21 minutes — donc `unavailable` signifie que le collecteur s'est arrêté, pas que la voiture est silencieuse. Une seule automatisation suffit : prévenez-moi quand il n'est ni `fresh` ni `no_new_data` depuis une heure.

Les réglages comportent une nouvelle carte **📡 Lien cloud** : les 24 dernières heures en bandeau de fenêtres de cinq minutes, et sept jours de compteurs — nombre de lectures, combien portaient une trame actuelle, combien ont échoué, combien le cloud a refusées, et combien de connexions chaque partie de Mate a dépensées. Chaque case et chaque libellé s'explique au survol. Le même tableau entre maintenant dans le paquet de diagnostic.

Deux choses plus petites. Un âge au-delà d'un jour s'écrit en jours : neuf jours sans contact se lisaient « 216h ». Et le contrôle de santé de Mate ne déclare plus un processus mort pendant que le cloud lui refuse l'entrée : il attend, et il le dit.

Sous l'énergie d'un trajet, l'étiquette **getEC** devient **Mesurée par la voiture** : c'était le nom d'un point d'accès du cloud, pas un mot pour les gens. **Cloud Leapmotor** devient **Historique Leapmotor** pour la même raison — les deux chiffres viennent du cloud, et ce qui change c'est lequel : le trajet tel que l'historique du cloud l'enregistre, ou l'énergie que la voiture a elle-même mesurée sur cette fenêtre. **Estimation Mate** est inchangée.

> Ce manuel s'adresse à celles et ceux qui *utilisent* Mate, et non à ceux qui le développent. Il explique
> comment le configurer depuis le début et ce que fait chaque page. Pour les détails techniques internes, voir `ARCHITECTURE.md`.

---

## Sommaire

1. [Qu'est-ce que Mate (et ce qu'il n'est pas)](#1-quest-ce-que-mate-et-ce-quil-nest-pas)
2. [Avant de commencer : les prérequis](#2-avant-de-commencer--les-prérequis)
3. [Installation](#3-installation)
4. [Premier démarrage : la configuration guidée](#4-premier-démarrage--la-configuration-guidée)
5. [Découvrir l'interface](#5-découvrir-linterface)
6. [Les pages, une par une](#6-les-pages-une-par-une)
   - [Aperçu](#aperçu) · [Trajets](#trajets) · [Carte](#carte) · [Recharges](#recharges)
   - [Prix de recharge](#prix-de-recharge) · [Statistiques](#statistiques) · [Événements](#événements) · [Rapports](#rapports)
   - [Santé de la batterie](#santé-de-la-batterie) · [Entretien](#entretien) · [Commandes](#commandes)
   - [Programmation](#programmation) · [Préparer le véhicule](#préparer-le-véhicule)
   - [Navigation](#navigation) · [Véhicule](#véhicule) · [Wallbox](#wallbox)
7. [Paramètres](#7-paramètres)
8. [Les intégrations en détail (Wallbox, ABRP, MQTT)](#8-les-intégrations-en-détail)
9. [Mode démo](#9-mode-démo)
10. [Questions fréquentes et résolution des problèmes](#10-questions-fréquentes-et-résolution-des-problèmes)
11. [Glossaire](#11-glossaire)

---

## 1. Qu'est-ce que Mate (et ce qu'il n'est pas)

**LeapMotor Mate** est une application que vous installez vous-même (auto-hébergée) et qui sert de
« compagnon » à votre voiture électrique Leapmotor. Elle se connecte au **cloud Leapmotor** (le même
que celui auquel parle l'application officielle), lit l'état de la voiture et, à partir de ces données,
reconstitue toute seule :

- vos **trajets** (distance, durée, consommation, récupération au freinage) ;
- vos **recharges** (énergie, puissance, type, coût) ;
- les **coûts** et l'**efficacité** dans le temps ;
- la **santé de la batterie** et les **échéances d'entretien**.

En plus, elle vous permet d'**envoyer des commandes à distance** (verrouillage, climatisation, préparation
du véhicule, programmations…) et, si vous le souhaitez, d'intégrer les données avec **Home Assistant**
(via MQTT), avec **A Better Routeplanner (ABRP)** et avec votre **wallbox**.

**Ce que Mate NE fait PAS / limites importantes :**

- **Il ne parle pas directement à la voiture.** Tout passe par le cloud Leapmotor. Quand Mate « interroge »
  le cloud (polling), il lit le **dernier état connu** : il *ne* réveille *pas* la voiture et *ne* décharge
  *pas* la batterie. C'est une opération sûre et économique.
- **Électriques et à prolongateur d'autonomie.** Sont prises en charge les **T03, B03X, B05, B10, C10**.
  Leurs versions **REEV**, avec prolongateur d'autonomie à essence, sont prises en charge depuis la
  **4.7.0** : la page REEV, le carburant par trajet et par période et les packs de batterie REEV de
  l'assistant se trouvent tous dans la version ordinaire. Sur un prolongateur d'autonomie, la
  régénération n'est **pas** affichée — un générateur qui recharge la batterie pendant que vous
  roulez ne se distingue pas d'un freinage — et la consommation électrique d'un trajet avec le
  générateur reste dans la version BetaTester, où on peut la surveiller.
- **Uniquement le cloud européen (Leapmotor International / Stellantis).** Les comptes enregistrés sur des
  serveurs d'autres régions (ex. Chine) ne parviennent pas à se connecter. Hors d'Europe, pour le moment,
  Mate n'est pas utilisable.
- **Ce n'est pas un outil de comptabilité.** Il estime le coût *à partir de la télémétrie* ; il ne suit pas
  les moyens de paiement, les factures ou les abonnements des bornes.

---

## 2. Avant de commencer : les prérequis

Pour configurer Mate, il vous faut trois choses :

1. **Un compte Leapmotor dédié à Mate.** ⚠️ **Très important.** Créez (ou réservez) un compte Leapmotor
   utilisé **uniquement** par Mate. Leapmotor n'autorise que peu de sessions simultanées par compte : si le
   même compte est aussi connecté dans l'application officielle, dans une autre intégration ou dans une
   seconde instance de Mate, les clients s'« expulsent » mutuellement la session. Le résultat : une rafale
   de *« Token non valide »* / des reconnexions répétées, la voiture qui passe **hors ligne** et des
   **données perdues** (trajets et recharges non enregistrés). C'est la cause numéro un des problèmes
   signalés. *Solution :* un compte secondaire avec un **mot de passe utilisé uniquement dans Mate**.

2. **Rien à télécharger pour le certificat de l'application.** Mate a besoin du certificat TLS de
   l'application Leapmotor (`app.crt` + `app.key`) pour se connecter — il est **identique pour tout le
   monde** (celui de l'application, pas de votre compte). Il est fourni avec Mate et s'installe tout seul
   au premier démarrage : il ne vous est jamais demandé.

3. **L'e-mail, le mot de passe et le code PIN d'opération de la voiture.** Le **PIN à 4 chiffres** est celui que
   vous utilisez aussi dans l'application officielle pour autoriser les commandes à distance (verrouillage,
   climatisation…).

> 💡 Vous voulez juste jeter un coup d'œil sans rien configurer ? Sautez tout et utilisez le
> **[mode démo](#9-mode-démo)** : Mate démarre avec un mois de données fictives réalistes, sans voiture et
> sans compte.

---

## 3. Installation

Mate fonctionne de la même manière dans trois environnements (l'interface est identique) :

- **Comme module complémentaire de Home Assistant** — la façon la plus simple si vous avez déjà Home
  Assistant. On ajoute le dépôt du module complémentaire, on installe « LeapMotor Mate » et on l'ouvre depuis
  la barre latérale de HA (ingress). Dans ce cas, Mate peut aussi lire votre **wallbox** directement depuis
  Home Assistant.
- **Comme conteneur Docker autonome** (par exemple sur un NAS) — via `docker-compose`. Dans ce cas,
  l'application est accessible depuis le navigateur sur le **port 4000**
  (`http://ADRESSE-DU-SERVEUR:4000`).
- **Comme application de bureau** — [**MateDesktop**](https://github.com/ProtossBlaster/MateDesktop) est le
  même Mate empaqueté pour **macOS et Windows**, pour ceux qui n'utilisent ni Home Assistant ni Docker :
  vous téléchargez, vous ouvrez, et vous retrouvez le même assistant de configuration. Sous Windows il est
  distribué **dans un `.zip`** — décompressez-le d'abord, puis lancez l'installateur : un `.exe` téléchargé
  depuis Internet n'a pas encore de réputation auprès de SmartScreen et se fait bloquer à l'entrée. Son serveur
  web n'écoute que sur cet ordinateur ; utilisez Docker ou le module complémentaire depuis un autre appareil.

Les instructions d'installation pas à pas (dépôt, compose, etc.) se trouvent dans le **README** du projet et
sur la page **Docker Hub**. Une fois lancé, le *premier accès* est identique pour les deux et est décrit
ci-dessous.

> 📱 **Sur votre téléphone.** Mate n'est pas une application mobile et ne peut pas l'être : il doit
> interroger le cloud pendant des années, et un téléphone suspend ce qui tourne en arrière-plan.
> Vous pouvez toutefois le placer **sur votre écran d'accueil** : ouvrez Mate dans le navigateur du
> téléphone, puis *Partager → Sur l'écran d'accueil* sur iPhone, ou *⋮ → Ajouter à l'écran d'accueil*
> sur Android. Il prend l'icône de Mate et s'ouvre en plein écran, sans la barre d'adresse ni la
> barre d'outils — environ 110 px d'écran récupérés. Cela reste un raccourci vers le serveur que
> vous faites tourner : s'il est éteint, il n'ouvre rien.

> 🔒 **Sauvegarde.** Toutes les données de Mate se trouvent dans un dossier persistant (`/data`) : la base de
> données, la clé de chiffrement des secrets (`secret.key`) et le certificat. Si vous faites une sauvegarde,
> **conservez la base de données avec sa `secret.key`** — sans la clé, les mots de passe et jetons enregistrés
> ne sont plus lisibles. Depuis la page Paramètres, vous pouvez télécharger une sauvegarde de la base de
> données à tout moment. Si vous restaurez une base **sans** sa clé, Mate l'écrit désormais dans le journal
> en les nommant — quels secrets il ne peut pas lire et quoi faire — au lieu d'échouer plus tard comme une
> erreur de connexion. Trajets, recharges et coûts ne sont pas chiffrés et reviennent toujours.


**Comment Mate se met à jour.** Le badge **↑ vX.Y.Z** à côté de la version, en haut à gauche, indique
qu'une version plus récente est sur GitHub (vérifié toutes les 6 heures). C'est un avis, pas un
bouton : ce sur quoi tu appuies dépend de la façon dont tu fais tourner Mate.

- **Module complémentaire Home Assistant** — rien à faire à la main. Home Assistant propose la mise à
  jour sur le module lui-même, et appuyer dessus est toute la procédure. Si le badge n'est pas encore
  apparu : *Add-on Store → ⋮ → Rechercher des mises à jour*. Tes données (`/data`) restent en place.
- **Docker** — télécharge la nouvelle image et recrée le conteneur :

  ```
  docker pull ghcr.io/protossblaster/leapmotor-mate:latest
  docker compose up -d          # ou : docker rm -f <conteneur> && docker run … comme avant
  ```

  La base de données est dans le volume, pas dans l'image : rien n'est perdu.
- **MateDesktop** — rien à télécharger : l'application récupère Mate depuis le dépôt **à chaque
  démarrage**, donc la fermer et la rouvrir *est* la mise à jour.

**Ce qui change dans la v3.14.2 🆕**

- **Les trajets fusionnables sont dessinés une seule fois.** La vue proposait des paires, donc un
  trajet situé entre deux autres apparaissait deux fois. Une série de trajets forme désormais un
  seul bloc avec un connecteur entre chaque paire voisine — la fusion elle-même ne change pas.
- **L'arrêt à l'intérieur d'un trajet fusionné est marqué sur son graphique**, ombré et annoté de sa
  durée : il ne ressemble plus à une perte de signal.
- **La note d'une recharge fusionnée décrit toute la session**, pas seulement son premier morceau.
- **Le temps restant et l'« objectif de la recharge programmée »** disent ce qu'ils sont vraiment :
  l'objectif de la PROGRAMMATION de recharge, utilisé seulement tant qu'elle est active. La limite
  haute que tu règles dans l'application de la voiture, le cloud ne la transmet pas.
- **Les réglages préviennent si le seuil de détection dépasse le courant que ta voiture appelle.** Un
  seuil trop haut n'enregistre pas « aucune recharge » : il en enregistre la moitié.
- **Le paquet de diagnostic se télécharge depuis un téléphone.** C'était une navigation de page, que
  le webview de Home Assistant abandonne en silence ; c'est un lien de téléchargement normal.

**Dans la v3.14.3–3.14.4 🆕** — avec deux voitures, une **commande atteint la voiture que tu as choisie, mise en forme selon son modèle**. Jusqu'à ces versions, la session qui parle au cloud restait sur la première voiture listée par le compte : verrouillage, coffre, vitres, climatisation et les commandes de recharge partaient vers celle-là quoi que dise le sélecteur — de même que la photo et les consommations venant du cloud. Le modèle était lu sur cette même voiture : sur un compte avec deux modèles **différents**, la position des vitres et les commandes de climatisation et d'arrêt A/C étaient construites selon les règles de la mauvaise voiture. Avec une seule voiture, ou deux du même modèle, rien ne change.

**Dans la v3.14.5 🆕** — deux autres endroits répondaient encore pour l'installation entière au lieu de la voiture choisie : les **consommations gardées en cache** (vous regardiez les Statistiques d'une voiture, vous changiez dans la demi-heure, et on vous montrait les kilowattheures de la première) et le **début de service** de l'entretien, dont la date de livraison et le kilométrage étaient partagés entre les voitures — et toutes les échéances se comptent à partir de là. Avec une seule voiture, rien ne change.

**Dans la v3.14.6 🆕** — la ligne **Sécurité** n'apparaît plus sur les voitures qui ne la transmettent pas. La C10 n'envoie pas ce signal du tout (mesuré sur deux C10, dont une pendant dix-sept jours consécutifs), et lire cette absence comme un zéro affichait *« Inactif »* — ce qui, sur une ligne de sécurité, se lit *votre voiture n'est pas protégée*. Une voiture qui le transmet, comme la B10, ne change pas.

---

## 4. Premier démarrage : la configuration guidée

Au premier accès, Mate affiche un **assistant** (procédure guidée). En haut, vous pouvez choisir la langue
(🇫🇷 Français). Ensuite :

### Étape 0 — Choisissez comment commencer

Deux boutons :

- **▶ Configurer ma voiture** — la configuration proprement dite (voir la suite).
- **🧪 Essayer la démo** — entre en mode démonstration avec des données fictives. Vous pouvez en sortir quand
  vous voulez.

### Étape 1 — Connexion au compte

Saisissez :

- **E-mail du compte Leapmotor**
- **Mot de passe**
- **Code PIN d'opération** (4 chiffres)

> ⚠️ Ici, Mate vous rappelle d'utiliser **un compte dédié uniquement à Mate** (voir
> [prérequis](#2-avant-de-commencer--les-prérequis)).

Appuyez sur **🔍 Détecter ma voiture**. Mate vérifie les identifiants et lit dans le cloud le **modèle et le
numéro de châssis (VIN)**. Si tout se passe bien, vous voyez une fiche « Voiture détectée » avec
`Leapmotor <modèle> · VIN ···xxxxxx`.

### Étape 2 — Batterie

Selon le modèle :

- si la version européenne n'a **qu'une seule variante** de batterie, Mate la détecte tout seul (ex. T03 →
  37,3 kWh) ;
- s'il y a **plusieurs variantes** (ex. B10 Pro 56,2 kWh / Pro Max 67,1 kWh ; C10 RWD 67,0 / AWD 81,9),
  choisissez la vôtre ;
- si la détection échoue, vous pouvez **saisir la capacité à la main** (en kWh).

> La capacité indiquée est celle **utile/nette** (celle qui compte vraiment pour les consommations et les
> coûts) et peut toujours être corrigée par la suite, depuis Paramètres → Batterie.
> À côté se trouve la **Référence SoH** : la capacité à l'état neuf sur laquelle se mesure la santé
> batterie. Mate l'enregistre la première fois que tu sauvegardes la capacité puis n'y touche plus,
> afin qu'adopter une valeur mesurée (déjà vieillie) ne puisse pas ramener la santé à ~100 % et
> masquer le vieillissement. Si elle a été mal enregistrée, la santé peut dépasser 100 % : corrige-la là.
> Avec plusieurs voitures, chacune a la sienne : le champ montre celle de la voiture sélectionnée.

> **Si une valeur par défaut de Mate a depuis été démentie 🆕**, Réglages → Batterie le dit sur
> place et propose le chiffre corrigé en un bouton — il ne réécrit jamais la valeur dans ton dos.
> Aujourd'hui il s'agit de la **C10 RWD** : 69,9 kWh est la valeur de la plaque, et les recharges
> réelles donnent une batterie utile de 67,0.

### Étape 3 — Connexion

Appuyez sur **Connecter et démarrer**. Mate enregistre la configuration, se connecte et vous amène à
l'**Aperçu**. À partir de ce moment, le « poller » commence à collecter des données en arrière-plan : les
premiers trajets et recharges apparaîtront au fur et à mesure que vous roulez et rechargez.

---

## 5. Découvrir l'interface

L'interface se compose de :

- **Menu latéral (barre latérale)** — la liste des pages (voir ci-dessous) : d'abord les plus ouvertes, puis les
  autres en trois groupes, *Activité*, *Analyse* et *Voiture*. Sur petit écran, il s'ouvre avec l'icône ☰.
- **Thème et largeur du menu 🆕** — les trois boutons en bas du menu choisissent le thème : *Clair*, *Sombre* (celui
  de Mate au départ) ou *Comme l'appareil*, qui suit le téléphone ou l'ordinateur. Le bouton à côté, sur un écran
  large, réduit le menu à ses icônes. Les deux choix restent dans ce navigateur ;
  dans MateDesktop, jusqu'à la D1.2.5, ils durent jusqu'à sa fermeture.
- **En-tête** — titre de la page, éventuel **avis de mise à jour** disponible (↑ vX.Y.Z) et le bouton
  **Actualiser**.
- **Bouton Actualiser** — force une lecture immédiate de l'état de la voiture, sans attendre le cycle
  automatique. Utile après avoir envoyé une commande.
- **Bandeau « jamais configurée » 🆕** — un bandeau orange en haut de chaque page lorsqu'une voiture
  est arrivée dans Mate **toute seule**, sans passer par l'assistant : cela arrive à la **deuxième
  voiture** ajoutée à une installation où la connexion était déjà faite. Tant que personne n'a répondu
  pour elle, cette voiture utilise la **batterie par défaut de son modèle**, ce qui fausse ses kWh, son
  prix au kWh et sa consommation. Le bouton ouvre l'assistant, où la batterie et le code PIN se
  choisissent.

En bas du menu, vous trouvez **Paramètres**, et **Déconnexion** *uniquement si vous avez
défini un mot de passe d'accès* — celle-ci ferme la session du mot de passe, rien d'autre. Sans mot
de passe, elle n'apparaît pas, car il n'y a rien à fermer.

**Pour changer le code PIN de la voiture 🆕** — si vous le changez sur la voiture, rien à délier :
allez dans **Paramètres → Véhicule**, sous l'adresse du compte se trouve **Code PIN d'opération de cette
voiture**. Chaque voiture a son propre PIN, celui réglé sur la voiture ; avec deux voitures, choisissez
d'abord la voiture. Il se saisit deux fois, avec un œil pour le relire, et prend effet immédiatement —
aussi bien pour les commandes depuis la page que pour celles venant de Home Assistant. Demandé par
**@alextchao** (#225).

**Si deux Leapmotor partagent votre compte 🆕** — un **sélecteur de voiture** apparaît dans l'en-tête,
à côté du badge du modèle. Il n'est là qu'à partir de la deuxième voiture : avec une seule Leapmotor,
rien ne change. Choisissez une voiture et tout la suit — l'Aperçu, les Statistiques, les trajets, les
recharges, les rapports, les commandes que cette voiture autorise et ses entités Home
Assistant. Votre choix est mémorisé. Sur un téléphone, le sélecteur se trouve dans le menu ☰, sous l'en-tête.

Les réglages restent partagés, car ils diffèrent rarement sous un même toit : tarifs, devise, fuseau
horaire, position du domicile. Ce qui appartient à la voiture reste à la voiture — la capacité de sa
batterie, son **code PIN d'utilisation**, son **jeton A Better Route Planner**, si c'est une prolongateur d'autonomie, ce qu'on peut lui
commander et les capteurs dont elle dispose réellement. Les deux voitures sont suivies par **un seul
Mate** : un collecteur, une base de données, une session vers le cloud Leapmotor, au lieu de deux
installations qui se déconnectent mutuellement.

**Pour délier le compte Leapmotor** — ce qui est autre chose — allez dans **Paramètres → Véhicule →
🔓 Déconnexion**. Cela efface les identifiants enregistrés et rouvre l'assistant ; le certificat, les
trajets et les recharges restent.

De nombreuses pages **se mettent à jour toutes seules** environ toutes les 30 secondes ; ainsi les valeurs
« en direct » (état, recharge en cours…) restent fraîches sans recharger la page.

Un calendrier garde dans l'adresse de la page le mois que vous regardez : un rechargement — celui de la
page ou le vôtre — ramène ce mois avec le jour ou la période que vous aviez ouverts ; **Revenir à
aujourd'hui** revient au mois en cours. **Santé de la batterie** fait de même avec les vues choisies sur
ses deux graphiques.

**La langue, la devise et les unités** se changent depuis *Paramètres → 🌍 Langue et Devise* :

- **Langue :** Italiano, English, Français, Deutsch, Polski, Nederlands, Português, Español, Čeština, Hrvatski.
  *(Un manuel écrit comme celui-ci existe en français, anglais, italien, allemand et espagnol.)*
- **Devise :** pour les coûts (€, £, …).
- **Unités :** métriques (km, °C) ou impériales UK/US (miles, °F). Les données restent toujours enregistrées
  en km/°C ; seule change la façon dont elles sont **affichées**.

---

## 6. Les pages, une par une

L'ordre ci-dessous est le même que celui du menu latéral.

### Aperçu
**(menu : Aperçu)** — La page d'accueil. En haut, il y a une **carte principale** avec l'image de la voiture
et l'état en direct :

- **pourcentage de charge (SoC)** et autonomie estimée ;
- **icônes d'état** qui changent de couleur : verrouillage (vert = fermé, ambre = ouvert), coffre (rouge s'il
  est ouvert), vitres (violet si ouvertes), climatisation, etc. ;
- **commandes rapides** (verrouiller/déverrouiller, localiser la voiture…), déjà « conscientes » de l'état
  actuel ;
- quand la voiture est **en charge**, une **animation** montre le flux d'énergie ainsi qu'une étiquette avec
  l'estimation du temps « jusqu'à X % » (X = la limite de charge que vous avez définie dans la voiture) ;
- une étiquette **« Câble branché (Pas en charge / Charge terminée) »** quand le câble est inséré mais qu'aucune charge active
  n'est en cours ; *Charge terminée* quand la batterie a atteint la limite de charge réglée dans la
  voiture. À côté, si vous avez défini une **charge programmée**, la plage horaire de la
  voiture s'affiche (par exemple **« Charge 01:50 – 12:00 »**) : c'est la réponse à « le câble est
  branché, pourquoi ça ne charge pas ? ».

Plus bas, vous trouvez des mini-statistiques et un **indicateur de « réactivité voiture »** (une pastille
🟢/🟡/🔴, ⚪ s'il n'y a pas de données) : il résume à quel point la voiture a répondu aux dernières commandes
envoyées.

Quand la voiture alimente un appareil externe via l'adaptateur **V2L** (vehicle-to-load), l'Aperçu affiche un
**bloc V2L** avec l'**état** (Actif / Inactif) et deux lignes, chacune avec sa puissance et l'énergie de la
session :
**De la batterie** est ce que la voiture mesure : tout ce qui sort de la batterie, pour votre appareil et pour
la voiture elle-même. **Vers l'appareil, estimation** est ce chiffre moins la consommation de la voiture, et
porte un **~** devant. La voiture ne dit pas combien arrive à la prise : Mate retire donc ce qu'elle consommait
juste avant, et jamais moins de 300 W. Cette consommation monte et descend, si bien qu'avec de petites charges
l'estimation peut être très éloignée : sur une B10 qui alimentait une maison à travers un compteur, Mate a
estimé 60 Wh là où le compteur en a mesuré 45, alors que 118 sont sortis de la batterie. Pour un chiffre exact,
mettez un compteur sur la charge.
La puissance est la moyenne de la dernière minute, et la barre va jusqu'à 3500 W. Le bloc se rafraîchit environ
toutes les **10 s** pendant une session. Si la voiture perd le réseau, rien n'est compté jusqu'à son retour. Il
est en **lecture seule** : le V2L se déclenche depuis la voiture (levier sur P + un appareil branché), pas
depuis Mate.

La carte **Dernière position connue** affiche aussi le tracé GPS du dernier trajet du jour — pendant la
conduite, celui du trajet en cours — comme le détail du trajet.

**La dernière recharge dit les deux 🆕** — la tuile **Dernière recharge** met en avant le même chiffre que
la ligne de cette recharge dans Recharges : à la maison, avec un compteur de wallbox, les kWh
**🔌 wallbox (à payer)**, et en dessous ce qui est arrivé dans le pack —
*🔋 12,0 kWh dans la batterie (DC) · rendement 81 %* ;
ailleurs le chiffre de la batterie, avec les kWh de la borne sur une ligne à part là où vous les avez
saisis. Le coût en dessous est le coût du nombre au-dessus. Avant, seul le chiffre de la batterie
s'affichait, à côté d'un coût calculé sur l'autre.

**L'autonomie à votre limite de charge, et à 100 % 🆕** — sous l'autonomie estimée, Mate indique
combien la voiture ferait **à la limite à laquelle vous la chargez vraiment** (80 %, par exemple),
avec à côté la valeur à 100 %. Si la voiture n'annonce aucune limite en dessous de 100, la ligne est
unique : le même chiffre n'est jamais imprimé deux fois.

**La température extérieure, depuis la météo 🆕** — le cloud Leapmotor envoie la température de
l'habitacle mais jamais celle de l'air extérieur, et l'application officielle non plus. Avec
l'interrupteur activé, tant que la voiture est éveillée Mate interroge
[Open-Meteo](https://open-meteo.com) sur sa position — au plus une fois toutes les 20 minutes ou tous
les 10 km, au premier des deux — et affiche la valeur à côté de celle de l'habitacle. C'est
**désactivé par défaut**, parce que la requête envoie la position de la voiture à Open-Meteo :
l'unique interrupteur se trouve dans *Réglages → valeurs par défaut des trajets*. La même donnée
devient une entité **Température extérieure** dans Home Assistant et donne à chaque trajet des
relevés en route, d'où viennent sa température la plus haute et la plus basse. Si le cloud n'envoie
pas de position GPS, Mate utilise la dernière qu'il avait, mais seulement tant que le kilométrage n'a
pas changé ; une voiture conduite sans GPS garde la dernière valeur.

#### Les trois températures : habitacle, cible A/C, batterie
Toutes les Leapmotor n'envoient pas les trois. Mate distingue **trois situations différentes**, car les
confondre produit des valeurs absurdes :

- **le capteur existe mais cette mise à jour ne l'a pas apporté** → la ligne reste et affiche **« — »** ;
- **le zéro est une vraie mesure** (une batterie réellement à 0 °C, en hiver) → Mate affiche **0 °C**, car
  c'est la mesure qui compte le plus ;
- **la voiture n'envoie jamais ce capteur** → la ligne **n'est pas affichée du tout**, et l'entité
  correspondante dans Home Assistant est **supprimée**.

Le dernier cas est **mesuré, pas déduit du modèle** : Mate ne l'affirme qu'après environ une demi-heure de
mises à jour où cette valeur n'est jamais arrivée — une installation neuve affiche donc toutes les lignes,
et si un capteur se met à répondre, la ligne (et l'entité) **revient d'elle-même** en quelques heures.

Si vous utilisez la condition de température dans **Préparer le véhicule** (« pré-refroidir uniquement
au-dessus de 25 °C »), une température **inconnue** ne déclenche pas la préparation et l'écrit dans le
journal. Avant, elle comptait pour 0 °C : sur une voiture sans capteur d'habitacle, la condition
« en dessous de 5 °C » était donc satisfaite à **chaque mise à jour, toute l'année**.

### Trajets
**(menu : Trajets)** — La liste de vos déplacements, un par conduite. Pour chaque trajet, vous voyez
**distance, durée, consommation (kWh/100 km), énergie récupérée** au freinage et le **coût** estimé.

- En cliquant sur un trajet, vous ouvrez le **détail**, avec le **tracé GPS** sur la carte et les données de
  ce trajet précis.
- L'en-tête d'un jour ouvert dans le calendrier indique la batterie consommée par ses trajets :
  *84,4% → 51,6% (−32,8%)* ou, si la voiture a chargé entre deux trajets, *−45,3%* consommés et *⚡ +40,2%* chargés,
  ainsi que le temps de conduite de la journée. Sur un téléphone, la ligne de chaque trajet affiche
  aussi sa batterie, *84,4→51,6% (−32,8%)*, sous la durée.
  Un **Maj+clic**, un glisser de la souris sur les jours ou, sur un téléphone, un appui long sur un jour
  ouvre **plusieurs jours à la fois** : un en-tête pour toute la période, puis chaque jour avec le sien.
- Vous pouvez **fusionner** deux trajets coupés par erreur (Fusionner 🔗) ou les **séparer** à nouveau, et
  **supprimer** un trajet.
- Les arrêts brefs (feux, embouteillages) **ne** coupent **pas** un trajet : une conduite reste une seule
- **Un trajet abandonné par le cloud se termine quand la voiture a parlé pour la dernière fois.**
  Si la liaison tombe pendant que vous roulez, Mate ferme le trajet de lui-même au bout d'une
  demi-heure — mais il le date de la **dernière vraie nouvelle**, pas du moment où il s'en est
  aperçu. La durée ne contient donc pas une demi-heure de silence, et la vitesse moyenne reste
  juste.
- **Une coupure ne laisse jamais un trajet ouvert.** Si Mate perd le cloud en cours de route et que
  la voiture roule encore quand la liaison revient dans la demi-heure, le trajet continue
  simplement. Si la voiture est alors garée ou en charge, le trajet se termine là, et les kilomètres
  parcourus pendant la coupure en font partie. Après un silence plus long, le trajet se termine à la
  dernière nouvelle de la voiture avant ce silence, et les kilomètres suivants sont traités comme
  tous ceux parcourus hors contact.
- **Un trajet se termine quand la voiture se termine 🆕.** Un trajet est clos sur le relevé qui
  montre la voiture **éteinte**, et c'est de ce relevé que vient sa fin : heure, niveau de charge,
  kilométrage, position et carburant. **Attendre en P avec la voiture allumée est donc un arrêt à
  l'intérieur du trajet**, et non sa fin — aller chercher quelqu'un et rentrer est un seul trajet,
  pas deux, et la consommation officielle que le cloud mesure de l'allumage à l'extinction
  appartient alors tout entière à ce trajet, sans moitiés à fusionner. C'est le premier relevé qui a
  *vu* la voiture éteinte : après une coupure de la liaison, il arrive donc plus tard que
  l'extinction elle-même. Une voiture qui n'indique pas si elle est allumée est close après environ
  une minute en P, comme avant, et de même lorsque le relevé en P est une image que le cloud répète
  depuis une demi-heure. La fin reste au dernier relevé lorsqu'il manque une donnée au relevé de
  l'extinction ou qu'un relevé suivant montre un autre kilométrage. Un trajet que Mate trouve encore
  ouvert à son redémarrage, voiture déjà garée, est clos sur son dernier point enregistré ; un
  trajet immobile en P pendant une demi-journée sur une voiture qui se déclare toujours allumée est
  clos là où elle s'est arrêtée.
- **Les kilomètres que Mate n'a pas vus ne sont pas ajoutés aux trajets qui les entourent.** Quand
  la liaison avec le cloud tombe plus longtemps qu'une courte coupure au sein d'un même trajet (voir
  ci-dessus), la voiture continue de rouler mais Mate ne la voit pas ; au retour, il ne trouve qu'un
  odomètre plus avancé. Ce saut peut contenir la fin d'un trajet, un arrêt et le début d'un autre,
  et **rien ne dit comment cela se répartit**. Si la voiture est alors garée, que son niveau de
  charge n'a pas augmenté et qu'aucune recharge n'a été détectée dans l'intervalle, Mate reconstitue
  un trajet à partir du seul saut, sans itinéraire. Sinon (un nouveau trajet déjà en cours, une
  recharge, ou un niveau de charge qui a augmenté), Mate n'attribue ces kilomètres à personne. Une
  ligne au-dessus du calendrier indique les kilomètres, la charge et le coût de ce mois-là, et la
  page **Statistiques** le cumul : *mesurés, mais non attribuables à un trajet précis — donc exclus
  des distances, des consommations et des coûts.*
  ⚠️ C'est pourquoi le total de Mate peut rester en dessous de l'odomètre de la voiture : la
  différence, c'est cette ligne.
  ligne.
- **Consommation officielle depuis le cloud 🆕** — lorsqu'elles sont disponibles, la **consommation,
  l'efficacité et le coût** d'un trajet proviennent de la **donnée officielle** Leapmotor (la vraie
  répartition **conduite / clim. / autre**) au lieu de la seule estimation par le % de batterie. Juste
  après un trajet, vous voyez l'estimation marquée **⏳ provisoire** ; dès que le cloud a traité la donnée
  (en général quelques dizaines de minutes), elle est **remplacée automatiquement** par l'officielle et la
  **répartition** apparaît dans le détail. Les trajets plus anciens ont un bouton **« Convertir avec les
  données officielles »**. Si le cloud n'a pas la donnée d'un trajet (cela arrive, sur toute voiture
  connectée), l'**estimation** reste — ce n'est pas une erreur. **Toujours actif**, sans configuration.
- **Dénivelé et température extérieure.** Le cloud Leapmotor ne donne ni l'un ni l'autre : quelques
  minutes après la fin d'une conduite, Mate confronte le tracé GPS du trajet à
  [Open-Meteo](https://open-meteo.com) (gratuit, sans clé, sans compte). Le détail gagne alors une
  **ligne d'altitude dans le graphique Données du trajet**, les mètres **montés et descendus**
  (ligne *Dénivelé + / −* ; son ⓘ explique comment ils sont comptés), et la température **la plus
  haute et la plus basse** du trajet — pas une moyenne, si bien qu'une montée de la vallée au col
  montre la vraie chute. À eux deux, ils expliquent une bonne part de la consommation d'une conduite
  : monter coûte de l'énergie, le froid coûte de l'autonomie. Les trajets enregistrés avant que cela
  existe ont un bouton **Calculer le dénivelé**, et la recherche automatique se désactive dans *Paramètres → Valeurs par défaut des trajets → Dénivelé et température du trajet*. Quand
  l'interrupteur de température extérieure est activé (voir *Aperçu*), les températures du trajet
  viennent des relevés pris **en route** ; cette recherche après coup reste le recours pour les
  trajets plus anciens 🆕.
- **Vent et météo 🆕.** Avec la même trace GPS, Mate demande à Open-Meteo le temps qu'il faisait pendant
  le trajet. *Météo* est la condition la plus marquante, avec la pluie moyenne par heure et la
  couverture nuageuse ; *Vent* la vitesse moyenne à 10 m, d'où il soufflait (la flèche montre vers où)
  et la plus forte rafale ; *Vent de face/arrière* la part qui soufflait contre la voiture ou derrière
  elle, en moyenne sur le parcours : un aller-retour par vent constant donne un résultat proche de
  zéro. Les valeurs sont horaires, donc un trajet court a celles de son heure. Les trajets déjà
  enregistrés sont complétés aussi, jusqu'à douze toutes les cinq minutes ; un trajet sans trace GPS,
  ou de 300 m ou moins, garde le tiret. Au plus cinq points du parcours et les jours du trajet sont
  envoyés, seulement si l'interrupteur du dénivelé est activé ; *Paramètres → Valeurs par défaut des
  trajets → Vent et météo du trajet* désactive la météo seule.
- **En mouvement et à l'arrêt 🆕.** Sous la durée, le détail la partage entre le temps en mouvement
  et le temps à l'arrêt pendant le trajet (feux, bouchons), d'après les relevés de Mate espacés de
  quelques secondes. Une pause entre trajets fusionnés ne compte ni pour l'un ni pour l'autre, et un
  trou dans les relevés apparaît comme *sans données* au lieu d'être attribué à l'un des deux.
- **Vitesse médiane 🆕.** Sous la vitesse moyenne, le détail donne la médiane des mêmes relevés en
  mouvement, la vitesse sous laquelle est restée la moitié d'entre eux. Un court passage rapide
  relève la moyenne d'un trajet en ville, tandis que la médiane garde son allure habituelle.
- **Vitesse max venant de la voiture 🆕.** Quand l'enregistrement du trajet dans le cloud de la
  voiture est associé au trajet (le même qui donne la consommation officielle), le détail affiche la
  vitesse maximale mesurée par la voiture elle-même. Les relevés de Mate sont espacés de quelques
  secondes et manquent les pics brefs — jusqu'à 21 km/h sur un B10 —, donc un trajet sans cet
  enregistrement garde la valeur relevée, signalée par un ⓘ.
- **Puissance max et régénération max 🆕.** Le détail indique la puissance la plus élevée fournie par
  la batterie et la plus élevée renvoyée au freinage, à partir de la tension et du courant de la
  batterie que Mate lit à chaque mise à jour. Les relevés sont espacés de quelques secondes, donc un
  pic bref entre deux échappe : les valeurs sont un minimum, et le ⓘ à côté le dit. Non affichées
  sur un prolongateur d'autonomie, comme la régénération.
- **Température de la batterie 🆕.** La voiture ne donne qu'une température de batterie — celle de sa
  cellule la plus froide, en degrés entiers — et le détail indique ses valeurs pendant le trajet
  sous forme d'une seule plage, de la plus basse à la plus haute, par exemple 19 – 22 °C ; le ⓘ à côté
  de la ligne précise qu'il s'agit de la cellule la plus froide. En hiver, la plage montre à quel
  point la batterie était froide et combien le trajet l'a réchauffée.
- **Graphique Données du trajet 🆕.** Le graphique sous la carte s'appelle *Données du trajet* et se
  divise en bandes qui partagent un axe du temps, une ligne de curseur et une bulle au survol, où
  les courbes sont groupées par bande : **conduite** (vitesse et puissance de la batterie —
  au-dessus de zéro fournie, en dessous renvoyée), **batterie** (SoC et autonomie estimée par la
  voiture) et **altitude avec la température de la batterie** (celle de la cellule la plus froide).
  Une bande a au plus deux échelles, une de chaque côté, chacune avec l'unité en haut et les
  chiffres dans la couleur de sa courbe. Le nom de chaque courbe au-dessus de sa bande l'affiche ou la masque —
  un carré vide signale une courbe masquée — et une bande dont toutes les courbes sont masquées se
  replie. Toutes les courbes sont affichées au départ ; le choix est mémorisé dans le navigateur
  pour tous les trajets. La bulle commence par l'heure, à la seconde près, et la minute du trajet.
  Pendant que la voiture roule, le même graphique s'affiche en direct en haut de la page Trajets, sous
  *🚗 En conduite* : il indique quand le trajet a commencé et à partir de quel niveau, la distance
  parcourue jusque-là, et s'allonge à chaque relevé.

- **D'où à où 🆕** — la ligne d'un trajet affiche **« A → B »**, et le *Résumé du trajet* de sa page nomme
  les deux extrémités. Une extrémité dans l'un de vos **lieux de recharge** affiche son nom suivi de «
  (lieu de recharge) » : renommer le lieu renomme donc ces trajets ; ailleurs, c'est l'adresse (un
  commerce ou une station par son nom, sinon la rue et le numéro, puis la commune). Mate la cherche peu
  après la fin du trajet auprès du service choisi dans *Paramètres → Recherche d'adresses*, où elle peut
  être désactivée. Une adresse manquante, par exemple sur un trajet plus ancien, est recherchée tout de
  suite par 🧭 dans le *Résumé du trajet*. La recherche trouve un trajet par l'une ou l'autre extrémité.
  Mate n'écrit plus d'adresses dans la note du trajet, qui reste la vôtre ; les notes écrites avant
  restent telles quelles.
- **Votre note + tags de conduite 🆕** (#107) — dans le détail d'un trajet, vous pouvez écrire une **note
  libre** (trafic, météo, type de route, toute remarque) et indiquer le **mode de conduite** (Confort /
  Normal / Sport) et le **One-Pedal** (activé/désactivé) utilisés. Mate ne peut pas les lire depuis la
  voiture — Leapmotor ne les envoie pas au cloud — vous les renseignez donc à la main ; ils aident à
  expliquer pourquoi deux conduites semblables ont consommé différemment.

- **Une période recherchée s'additionne toute seule 🆕** — les filtres de date ont toujours su
  sélectionner n'importe quelle fenêtre, mais les résultats affichaient les cartes sans rien
  totaliser : une période de facturation qui n'est pas un mois civil devait être additionnée à la
  main. Au-dessus des résultats figurent désormais les **trajets, les km et le coût** de cette
  période — les mêmes chiffres, de la même source, que le bandeau du mois sur le calendrier.

### Recharges
**(menu : Recharges)** — La liste des recharges. Pour chacune : **énergie ajoutée (kWh)**, **puissance
maximale**, **type** et **coût**, avec le **€/kWh effectif** bien en évidence.

- **Une recharge est une ligne 🆕** — la liste se lit comme celle des Trajets, avec une miniature de la
  courbe sur chaque ligne : la puissance (kW) au-dessus de l'état de charge (%). Un clic sur une ligne
  ouvre le reste en dessous : l'énergie en détail, le graphique, votre note et les actions. Le type, 🆓, ✎
  et 📍 se modifient sur la ligne même. **Tout déplier**, dans l'en-tête d'un jour, d'une période ou d'une
  recherche, ouvre toutes les lignes, et **Tout replier** les ferme.

Le type est classé par une étiquette :


- **Le bandeau « à confirmer » vous y emmène 🆕** (#240) — quand une recharge s'est terminée sans
  type, un bandeau apparaît en haut de la page. **Cliquez dessus** : il ouvre la recharge sur son
  jour du calendrier et la met en évidence, au lieu de vous laisser deviner quel jour c'était.
- **Quand une partie de la page ne se charge pas 🆕** — plusieurs blocs de Mate se remplissent un
  instant après l'ouverture de la page. Si l'un d'eux échoue, il **le dit désormais en dessous**,
  avec l'erreur et un **Réessayer**, au lieu de laisser un vide sans explication.
- **Domicile** (votre wallbox **ou une prise domestique**), **AC** (courant alternatif public),
  **Rapide/FAST** (DC), **HPC** (recharge ultra-rapide) et **Gratuit** ; en bas du menu, **✎ Manuel**
  pour le total payé (voir plus bas). Une recharge que personne n'a encore confirmée reste
  **❓ À confirmer** tant que vous n'en choisissez pas un.
- **Domicile ne veut pas dire wallbox.** *Domicile* désigne **où** vous avez rechargé, pas à partir
  de quoi : une prise ordinaire dans le garage est aussi une recharge à domicile. La différence
  compte pour le calcul : si le compteur d'une wallbox est relié (voir *Wallbox* plus bas), la
  recharge est facturée sur l'**énergie délivrée par le compteur** ; sinon, elle l'est sur
  l'**énergie arrivée à la batterie**, exactement comme une recharge publique. Entre les deux se
  trouve la perte en chaleur du chargeur, typiquement 10 à 15 %.
- **✎ Manuel — le total payé** — pour les bornes publiques aux tarifs compliqués (abonnements,
  frais de session…), vous **saisissez à la main le total réellement payé** : ouvrez le menu du
  type, tapez-le dans la ligne **✎ Manuel** en bas, puis **OK** (le **✎** à côté du type est le même
  champ). Cette valeur remplace l'estimation automatique et **ne touche pas au type de la
  recharge** : une recharge sans type se lit alors **✎ Manuel** et n'attend plus d'être confirmée,
  une recharge qui a un type le garde. Le coût sur la ligne porte la mention **facturé** au lieu de
  **est.**, et *Réinitialiser*, dans le ✎, ramène la valeur calculée. Les recharges saisies ainsi
  avant la v3.16.0 se lisent de nouveau **✎ Manuel**, avec leur prix : il n'y a rien à faire.
  Le ✎ s'ouvre sur le chiffre actuel, et **OK** sans le modifier n'enregistre rien.
- **Domicile / Public 🆕** — à côté de la carte *Répartition AC / DC*, il y en a une deuxième :
  **Domicile**, **Publique**, **🆓 Gratuit**, **✎ Manuel** et **À confirmer**, en anneau et une tuile
  chacune (les trois dernières seulement s'il y en a). Elles font toujours le nombre de recharges écrit
  au-dessus : une recharge au prix saisi à la main n'est pas comptée comme publique, une de type
  Gratuit non plus, et une recharge qui attend son type se voit comme telle. Une recharge à domicile
  marquée gratuite reste sous Domicile.
- **Une recharge abandonnée par le cloud se termine au dernier passage de courant 🆕** (#289) —
  quand la voiture s'endort câble branché, le cloud ne le dit pas : il répète les dernières
  nouvelles qu'il détient, et le câble y est toujours donné pour branché. La recharge restait
  ouverte jusqu'au réveil de la voiture — quatre heures comptées comme dix-neuf, et rien dans la
  liste tant qu'elle n'était pas close. Après une demi-heure sans nouvelle fraîche, Mate la ferme
  désormais toute seule et la date à la **dernière lecture avec du courant réel** : la durée ne
  contient plus la nuit de silence. Une pause de la wallbox n'est pas touchée — là, la voiture est
  éveillée et les nouvelles arrivent.
- **Les kWh de la borne 🆕** (#222) — sur une borne publique, Mate **n'a pas de compteur** : il ne lit
  que ce qui est entré dans la batterie, alors que la borne vous facture ce qui est sorti du sien.
  Vous pouvez saisir ce chiffre : dans la ligne ouverte de la recharge, sous l'énergie, il y a un
  **✎** ; le cadre **ne s'ouvre que si vous l'ouvrez** et la case est **toujours vide** — un clic de
  trop ne change donc rien, et valider à vide laisse tout en l'état. *Retirer* enlève une valeur
  erronée. Dès lors, ce nombre **tarife la recharge**, exactement comme le compteur de la wallbox à
  la maison, et affiche le **rendement** (ce que le chargeur embarqué a transformé en chaleur).
  L'énergie affichée par Mate reste celle **mesurée à la batterie**. Sur une **recharge fusionnée**, le
  chiffre que vous saisissez couvre les morceaux pour lesquels il a été saisi — une session fusionnée
  ensuite compte pour elle-même — et quand les morceaux se facturent sur des chiffres différents (le
  compteur a pris un morceau et pas l'autre, ou vous avez saisi le chiffre sur un morceau avant la
  fusion), la ligne et l'Aperçu affichent la somme, sous le mot *délivrés*, et le €/kWh divise par
  elle 🆕. Le rendement et la perte à côté des chiffres saisis n'apparaissent que si ces chiffres
  couvrent chaque morceau. Un compteur qui n'a pris qu'une partie vous laisse quand même voir et
  corriger l'énergie solaire saisie.
- **Ce qui est compté et ce qui ne l'est pas 🆕** — une recharge n'entre dans ces comparaisons que
  si elle a **les deux** chiffres, celui du compteur et celui de la batterie. Avec un seul des deux,
  le rapport dépasserait 100 %, ce qu'aucune borne ne peut faire. **Les recharges en cours restent
  de côté** : une session qui arrive encore n'a pas de total à comparer, et rejoint les totaux
  quand elle se termine.
- **Le mois dit les deux 🆕** — au-dessus du calendrier : *« 154,93 kWh délivrés · 142,57 dans la
  batterie »*. Le premier, c'est ce qui est sorti des compteurs (la wallbox, ou les kWh que vous avez
  saisis) ; le second, ce qui est arrivé dans le pack. Entre les deux, la perte de conversion que
  vous payez.
  **Énergie totale** sur la page Recharges et **Énergie chargée** dans les Statistiques sont le même
  chiffre *délivré*, avec *dans la batterie* en dessous quand les deux diffèrent. Une seule règle pour
  chaque total : le compteur de la wallbox là où il y en a un, les kWh de la borne là où vous les avez
  saisis, sinon le chiffre de la batterie.
- Même les recharges effectuées pendant que la voiture était éteinte/hors ligne sont **reconstruites** à
  partir du saut de pourcentage de charge.
- **Votre note 🆕** (#107) — chaque recharge a une **note libre** (dans la ligne ouverte, sous le
  graphique) pour ce que les chiffres ne capturent pas : l'emplacement de la borne, ombre/abri, sa
  fiabilité, les conditions de stationnement, la météo, toute remarque personnelle. *📝 Ajouter une note*,
  ou ✏️ à côté d'une note, ouvre le champ.
- **Où a eu lieu une recharge 🆕** — à côté de 📍, une recharge affiche la borne et son adresse, sinon votre
  **lieu de recharge** à cet endroit ou l'adresse, cherchée comme pour les trajets. Une adresse manquante,
  par exemple sur une recharge plus ancienne, est recherchée tout de suite par 🧭 à côté de 📍. La
  recherche trouve une recharge par ces noms, et l'export des recharges les reprend. Mate n'écrit plus
  dans la note de la recharge, qui reste la vôtre ; les notes écrites avant restent telles quelles.
- **Le compteur de la recharge 🆕** (#237) — chaque session emporte désormais **ce qu'affichait le
  compteur au moment où elle a commencé**. Mate l'inscrit tout seul sur tout ce qu'il voit, et l'a
  récupéré une fois sur les recharges déjà enregistrées. Sur une recharge que **vous saisissez**, une
  case *Compteur* : c'est le seul moyen de donner des kilomètres à une session antérieure à
  l'installation de Mate — rien de ces jours-là ne peut les fournir. Saisi dans **votre** unité (km
  ou miles).
- **Combien de km entre deux recharges 🆕** (#237) — sur la ligne, après AC/DC : *🛣 122 km*, d'après le
  compteur de la voiture. N'apparaît que si les **deux** recharges portent leur relevé et seulement si la
  voiture a réellement roulé : deux sessions le même après-midi n'écrivent rien plutôt qu'un zéro.
- **Importer les recharges depuis un tableur (CSV)** — *Importer des recharges depuis un CSV* vous
  donne un **modèle commenté** ; vous le remplissez dans Excel ou Numbers et vous le renvoyez. Deux
  colonnes seulement sont obligatoires, la date et l'énergie ; les autres — coût, AC/DC, pourcentages
  de charge, heure de fin et le **compteur 🆕** — sont facultatives. L'**export** des recharges se
  réimporte tel quel. **Réimporter le même fichier ne crée plus de doublons 🆕** (#237) : une ligne
  correspondant à une session déjà enregistrée la **complète** (elle y écrit le compteur) au lieu
  d'en ajouter une seconde, et Mate vous dit combien il en a ajoutées et combien complétées. Avant,
  tout doublait en silence. ⚠️ Sur une session déjà enregistrée, **seul** le compteur est écrit : un
  coût que Mate a calculé à partir d'une vraie courbe de charge n'est jamais écrasé.

- **Plusieurs jours à la fois 🆕** — le calendrier ouvre une période comme celui des Trajets (Maj+clic,
  un glisser de la souris sur les jours ou, sur un téléphone, un appui long sur un jour) : un en-tête
  avec les sessions, les kWh et le coût de la période, puis chaque jour avec le sien. L'en-tête d'un jour
  ouvert porte les mêmes totaux.
- **Une période recherchée s'additionne toute seule 🆕** — au-dessus des résultats, les **sessions,
  les kWh délivrés (avec la valeur en batterie à côté) et le coût** de cette fenêtre. L'électricité
  facturée du 22 au 21, ou toute autre période qui n'est pas un mois civil, ne se calcule plus à la
  main.

- **Graphique Données de la recharge 🆕** — dans la ligne ouverte, d'abord ce que disent les relevés : la
  température de la batterie du premier relevé au dernier, celle de l'air extérieur, de la plus basse à la
  plus haute, et la puissance moyenne ; puis un graphique en bandes sur l'axe du temps de la session,
  comme celui d'un trajet : **recharge** (la puissance DC de la voiture, à côté la puissance AC de la
  wallbox pour une recharge à domicile avec wallbox associée, et combien de minutes il restait selon la
  voiture), **batterie** (SoC) et **températures** (celle de la cellule la plus froide et, si la
  température extérieure est activée dans les Réglages, l'air extérieur à l'emplacement de la voiture).
  Le nom de chaque ligne au-dessus de sa bande l'allume et l'éteint, une bande dont toutes les lignes sont éteintes se
  replie, le navigateur retient le choix, et l'encadré au survol s'ouvre sur l'heure et le temps écoulé
  depuis le premier relevé. La comparaison AC-DC de la page Wallbox est ce même graphique. Pendant qu'une
  recharge est en cours, le même graphique s'affiche en direct parmi les cartes en haut de la page, avec
  la ligne de la wallbox à côté de celle de la voiture pour une recharge à domicile : il indique quand la
  recharge a commencé et à partir de quel niveau, et s'allonge à chaque relevé.

### Statistiques
**Onglets et Graphiques 🆕** (5.8.0) — Les Statistiques sont divisées en onglets : *Totaux* (les chiffres ci-dessous), *Consommation* (les chiffres de six semaines de la voiture, le graphique selon la température extérieure, la tendance du cloud), *Énergie* (les totaux de la voiture depuis le cloud ; absent de la démo), *Mois* et *Graphiques*. *Graphiques* trace n'importe quel relevé de la voiture sur la période choisie (de *24 heures* à *90 jours*, ◀ ▶ pour se déplacer, − + pour changer la durée, ou du–au ; 90 jours au plus). Chaque grandeur a sa bande ; au-dessus, une bande dit ce que faisait la voiture (garée, endormie, en conduite, en recharge, sans relevés…) ; au-dessous, les bandes des événements choisis. Seuls les relevés frais sont tracés, chaque colonne garde le plus bas et le plus haut, rien n'est moyenné ; des relevés espacés de plus de 30 minutes laissent un vide, traversé par une ligne pointillée pâle pour les grandeurs lentes. *Replier les arrêts* réduit les longs arrêts à un trait pointillé : l'axe du temps n'est alors plus régulier. Une vue prête change ce qui est dessiné et garde la période choisie ; la vue dessinée est marquée. Sous le graphique : le temps dans chaque état et la part de la période couverte par des relevés frais.

**(menu : Statistiques)** — Vos moyennes et totaux dans le temps : **distance des trajets
enregistrés** 🆕 (elle s'appelait *distance totale*, mais c'était toujours la somme des trajets
terminés — pas le compteur de la voiture) et nombre de trajets,
**distance moyenne par trajet**, **temps de conduite**, **consommation moyenne** (pondérée sur la distance) et
**meilleure**, **énergie consommée et rechargée** (l'énergie rechargée est ce que les bornes ont
**délivré**, avec le chiffre **dans la batterie** en dessous — la même paire que la page Recharges 🆕), **récupération** totale et moyenne, nombre de **sessions de
recharge**, avec les **tendances** correspondantes (efficacité et récupération dans le temps). Les totaux
incluent une carte **Total V2L** : l'énergie sortie de la batterie en V2L sur tout l'historique, avec en dessous
l'estimation de ce qui est arrivé aux appareils.

**Consommation en fonction de la température extérieure 🆕** — un point par trajet d'au moins 3 km des deux dernières années (un trajet fusionné est un seul
point) : sa consommation, celle qu'affiche *Trajets*, face à la température de l'air dans laquelle il a
été parcouru, avec une courbe de
tendance en pointillés qui les traverse, a·T³ + b·T² + c·T + d avec T en °C, tracée entre le trajet le
plus froid et le plus chaud. Sous le graphique figurent ses quatre nombres et son r² (la part de la
dispersion que la courbe explique, de 0 à 1) ; elle apparaît à partir de 8 trajets sur au moins 4
températures différentes. Les trajets longs pèsent davantage, si bien que la courbe se lit comme
l'énergie par kilomètre réellement parcouru. La bande ombrée autour d'elle dit à quel point la courbe
est sûre : avec 95 % de confiance la tendance réelle s'y trouve, étroite là où les trajets ont été
nombreux. En pointant le graphique, un encadré donne la température sous le curseur et la valeur de
la courbe à cet endroit, avec son ± ; sur un point, il liste aussi ses trajets. Sur une voiture à prolongateur d'autonomie, l'essence a la sienne. C'est la réponse à la question que se pose tout propriétaire
quand le froid arrive — *combien MA voiture consomme-t-elle vraiment à 5 °C ?* — à partir de votre
conduite et non d'un tableau. Il faut que les trajets portent une température extérieure (voir
*Aperçu*) ; sur des données réalistes, la tendance se lit après un mois de conduite environ.

**Coût aux 100 km 🆕** — ce que parcourir 100 km coûte réellement : **les euros dépensés**, divisés
par **les kilomètres parcourus**. Pas de prix au kWh ni d'estimation — la somme de ce que vous avez
payé sur la somme de ce que vous avez roulé, donc y compris les kWh qui n'ont fait avancer la
voiture nulle part (climatisation, préconditionnement, pertes du chargeur).

**Les euros et les kilomètres portent sur la même période 🆕** (#237) — une recharge terminée
**avant** le premier trajet enregistré n'a pas de kilomètres à elle pour être divisée, et n'entre
donc pas dans le calcul. Ceux qui avaient saisi une année de vieilles recharges voyaient des mois de
dépenses divisés par les kilomètres d'un seul après-midi : le chiffre sortait des dizaines de fois
trop élevé. Une recharge faite **après** le dernier trajet, elle, garde son argent — ces kilomètres
arriveront demain.

**Et il peut diviser par le compteur de la voiture 🆕** (#237) — si vos recharges portent un compteur
(voir *Recharges*), Mate mesure la distance entre la première et la dernière avec le compteur de la
voiture plutôt qu'avec les trajets reconstruits : de plein à plein, comme on a toujours mesuré le
carburant. **Cela fonctionne même sans aucun trajet enregistré**, ce qui est le cas de celui qui a
tout noté sur un carnet et installe Mate des mois plus tard. Mate choisit la base qui valorise **le
plus de ce que vous avez réellement dépensé** et le dit sous le chiffre — *« sur les 18422 km du
compteur »* plutôt que *« sur les km enregistrés »*. Sur un historique ordinaire, les trajets
l'emportent et rien ne change. Sur une version à
prolongateur d'autonomie, le carburant s'ajoute à côté de l'électricité — le carburant **brûlé**, au
prix qu'a coûté le réservoir, pas le plein entier : un plein payé est encore en grande partie dans le
réservoir 🆕. Si une recharge n'a pas de
prix, la carte le dit, car le vrai montant est alors plus élevé. Elle suit vos unités : en miles,
cela devient « aux 100 mi ».

À côté de l'argent, la carte indique désormais aussi **combien de kWh ces 100 km ont demandé**, avec
la mention *« temps à l'arrêt inclus » 🆕*. C'est un bilan, pas une somme de trajets : l'énergie
rechargée pendant la période, moins ce qui restait dans la batterie à la fin et n'y était pas au
début. Cela couvre donc tout ce qui est sorti du pack — conduite, climatisation,
préconditionnement, pertes du chargeur — et c'est pourquoi ce chiffre est **plus élevé que la
consommation en haut de la page Trajets**. Si une recharge de la période n'a pas de valeur
d'énergie, la carte le dit aussi : le nombre est alors un minimum.

**Depuis quand ces chiffres 🆕** — une ligne en haut de la page rappelle que **tous** les totaux des
Statistiques sont ceux enregistrés par Mate depuis son installation, avec la date de départ, et
**non** le total affiché par le compteur de la voiture.

**Ce que couvre chaque chiffre 🆕** — *Consommation moyenne* est la moyenne sur les kilomètres qui
**ont** une consommation, et « sur 452 km de 509 km » apparaît en dessous quand ils sont moins nombreux que le
total. *Énergie consommée* n'additionne que les trajets dont Mate connaît l'énergie : un trajet sans
cette donnée est **exclu**, et non compté comme zéro, et la tuile indique de combien de trajets elle
parle. Sur une voiture où chaque trajet porte sa consommation — presque toujours — rien de tout cela
ne s'affiche.

### Commandes
**(menu : Commandes)** — Les **commandes à distance**. D'ici, vous pouvez :

- **verrouiller/déverrouiller**, ouvrir le **coffre**, **localiser la voiture** (klaxon/phares) ;
- ouvrir ou fermer le **pare-soleil** du toit : la tuile indique de combien il est ouvert et, s'il
  s'est arrêté à mi-course, propose **Ouvrir** (en entier) et **Fermer**, les deux seules que la voiture
  exécute ;
- gérer la **climatisation** : refroidissement, chauffage, dégivrage, ventilation, **extinction** ;
- activer le **chauffage des sièges**, du **volant** et des **rétroviseurs** (là où c'est pris en charge) ;
- gérer la **limite de charge**.

La carte climatisation comporte une rangée de **tuiles de mode** (A/C AUTO · Refroidir · Chauffer · Ventiler ·
Dégivrage) : celle qui correspond au **mode réel de la voiture s'allume**, une seule à la fois, comme dans
l'application officielle. En dessous, trois commandes : un **curseur de température**, un **curseur de
ventilation** (1–7, ou plus si la voiture en a plus, p. ex. 1–9) et un **interrupteur de recyclage** (air frais / recyclage).

- Dans les **trois modes manuels** (Refroidir, Chauffer, Ventiler), vous réglez à la fois la **température
  cible** et la **vitesse de ventilation** : la voiture **reste dans ce mode et conserve la valeur** choisie.
- En **AUTO**, c'est la voiture qui gère elle-même la ventilation et le recyclage : ces deux commandes
  **affichent la valeur actuelle mais restent en lecture seule** (la température, elle, reste réglable).
- La **Ventilation Rapide** enclenche de façon fiable la vraie ventilation (**air seulement, ni chaud ni
  froid**) depuis n'importe quel état.

Quand vous envoyez une commande, Mate met aussitôt à jour l'interface de façon « optimiste », puis confirme à
la lecture suivante. Si le cloud accepte mais que la voiture ne confirme pas en quelques secondes, vous voyez
un avis **ambre** (« envoyé, ça a peut-être marché ») — ce n'est pas une erreur : souvent la commande aboutit
quand même (cela dépend de la couverture/de la veille de la voiture).

### Véhicule
**(menu : Véhicule)** — La fiche **état complet** de la voiture : tous les capteurs disponibles sur votre
modèle (charge, autonomie, température intérieure, rapport, portes, vitres, pneus, verrouillages, état de
charge…). Mate lit désormais aussi, en direct, les réglages de **climatisation** : la **vitesse de ventilation**
(1–7, ou plus si la voiture en a plus, p. ex. 1–9), le **recyclage de l'air** (air frais / recyclage) et le **mode de climatisation actif** (AUTO /
Refroidissement / Chauffage / Ventilation). Mate n'affiche **que ce que votre voiture rapporte réellement**
(certains modèles n'exposent pas certaines données). La tuile du pare-soleil indique de combien il
est ouvert — « 40% » au-dessus de « Ouvert » —, comme le font celles des vitres.

### Carte
**(menu : Carte)** — Tous les endroits où vous avez roulé, sur une seule carte. La position actuelle de la
voiture y figure (si la dernière donnée du cloud n'a pas de GPS valide, Mate **conserve la dernière position
valide** au lieu de faire disparaître la carte), et avec elle :

- **Le trajet de chaque déplacement**, tracé comme une ligne continue plutôt qu'en points épars, et jamais
  raccordé entre deux trajets différents.
- **Un pont magenta en pointillés là où le signal s'est perdu.** Un tunnel, une zone sans couverture, un
  hoquet du cloud : quand l'écart entre deux points enregistrés est bien plus grand que la cadence
  d'échantillonnage *de ce trajet-là*, Mate trace la liaison **en pointillés** au lieu d'un trait plein. Un
  trait plein signifie *la voiture a vraiment roulé là* ; des pointillés signifient *nous l'avons perdue
  ici*, et la droite entre les deux extrémités n'est pas une route.
- **Les lieux fréquents**, sous forme de bulles proportionnelles à la fréquence de vos arrêts, et les
  **bornes** que vous avez utilisées.
- **« Trajets affichés »**, une case sur la ligne de légende. Un long historique réduit la carte à une masse
  de lignes superposées : vous pouvez donc la limiter aux N trajets les plus récents ; **0 signifie tous**,
  et c'est ainsi qu'elle démarre. Limiter permet aussi à chaque trajet tracé de mieux épouser la vraie
  route, le budget de points étant réparti sur moins de trajets.

### Événements
**(menu : Événements)** — Ce qu'a fait la voiture, moment par moment : déverrouillée puis reverrouillée, une
porte ou le hayon ouverts et fermés, le câble branché et débranché, la climatisation allumée et éteinte,
READY activé et désactivé, la position où le pare-soleil s'est arrêté, chaque trajet et chaque recharge de leur début à leur fin, et chaque commande
envoyée depuis Mate. La liste s'ouvre sur les trois derniers jours, du plus récent au plus ancien, dans une
seule carte avec un titre par jour et une fine ligne par heure ; le point d'une ligne a la couleur du
bouton de son groupe. Les boutons au-dessus des groupes remontent plus loin — 3, 7 ou 30 jours, 3, 6 ou 12
mois, ou Tout —, comptés à partir d'aujourd'hui ; des dates saisies sous ⚙ l'emportent sur eux. Une longue
période arrive par tranches de mille lignes, la suivante se chargeant quand la fin de la liste apparaît à
l'écran.

- **Un début et une fin font deux lignes, reliées par un trait.** À gauche des heures, un trait de la
  couleur du groupe relie le point d'une fin à celui de son début, comme dans un graphe d'historique git :
  on voit d'un coup d'œil ce qui a duré en même temps, et combien de temps. La fin dit combien de temps
  l'état a duré — « Hayon fermé · après 35s » — et un clic sur le trait ou sur un point allume la paire et ses
  deux lignes sans faire défiler la liste. Quand le début précède les jours affichés, le trait sort,
  estompé, par le bas de la liste et la fin le nomme : « début 02 oct 2026 14:20:05 ». Un état encore en
  cours prolonge son trait jusqu'en haut et dit **(en cours)** seulement si la dernière donnée de la voiture
  est récente ; tant que le cloud répète une donnée ancienne (voiture en veille, ou sans couverture), la
  ligne indique à la place l'heure de cette donnée.
- **Le pare-soleil est une ligne là où il s'est arrêté** — « Pare-soleil ouvert à 50 % », « Pare-soleil fermé » — sans trait
  ni « après » : il reste ouvert des jours entiers, et un trait ne ferait que traverser toute la page. Une
  valeur vue dans une seule donnée n'apparaît pas : le pare-soleil en mouvement, ou un arrêt plus court que
  l'intervalle entre deux données.
- **Les heures sont celles de la voiture, à la seconde** : l'heure de la première donnée qui a montré le
  nouvel état. Le pointeur posé sur une heure l'affiche à côté de l'heure à
  laquelle Mate a enregistré la ligne. Les trajets, les recharges et les commandes n'ont que l'horloge de
  Mate ; à côté d'un signal des mêmes secondes, leur ordre peut donc différer de ces secondes.
- **Une fin répond à sa propre question.** READY désactivé : la distance parcourue et le niveau de charge
  avant et après. Climatisation allumée : à l'arrêt ou pendant un trajet, la température de consigne et la
  température extérieure ; Climatisation éteinte : l'habitacle avant et après. Câble débranché : l'énergie
  chargée et, si la première recharge a commencé plus de cinq minutes après le branchement (une borne qui
  attend sa programmation), combien de temps il a attendu. La fin d'un trajet ou d'une recharge porte les
  chiffres de Trajets et de Recharges. Ces chiffres ressortent du reste de la ligne ; un coût est en vert
  et le délai avant le début de la recharge en ambre.
- **Lieux** : une ligne à l'un de vos lieux de recharge (*Prix de recharge → Lieux de recharge*) le nomme ;
  le départ ou l'arrivée d'un trajet ailleurs porte son adresse, comme dans Trajets, et une recharge le nom
  de sa ligne dans Recharges.
- **La carte** reste masquée jusqu'à ce que **🗺 Afficher la carte**, au-dessus de la liste, l'ouvre (à
  côté de la liste sur un écran large, au-dessus sur un téléphone ou un écran plus étroit), et la fois
  suivante elle est telle que vous l'avez laissée. Chaque ligne avec une position a un 🌍 : il ouvre la
  carte si besoin, allume le point de la ligne, l'amène dans le champ et allume la ligne et l'autre moitié
  de sa paire. Un clic sur un point l'allume avec ses lignes et fait défiler la liste jusqu'à sa ligne la
  plus récente ; la ligne sous le pointeur allume son point tant que le pointeur y reste. Un point
  représente un endroit d'environ 110 m, ou un lieu de recharge entier. La ligne d'un trajet ou d'une
  recharge l'ouvre, et **← Événements** y ramène à la liste telle qu'elle était.
- **Une donnée fait un événement.** Une portière reste ouverte moins longtemps que l'intervalle entre deux
  données, donc un changement apparaît à la première donnée qui le montre. Un changement que la voiture a
  annulé entre deux de ses envois n'est jamais vu.
- **Filtres** : un mot (le nom de l'événement, le résultat d'une commande, un lieu, d'où est parti ou
  où est arrivé un trajet ou où a eu lieu une recharge — son nom ou son adresse complète — ou la note d'un
  trajet ou d'une recharge), les boutons de groupe
  (Sécurité, Portes, Vitres, Pneus, Recharge, Climat, Conduite, Commandes) et, sous ⚙, une période et des types
  isolés. Les filtres vivent dans l'adresse : un lien ou un rechargement les conserve.
- **Historique** : les événements sont dérivés des positions que Mate enregistre déjà ; sur une installation
  existante, le premier démarrage relit tout l'historique, une tranche par lecture, et jusqu'à la fin la page
  dit où elle en est. Les événements sont conservés aussi longtemps que les positions (*Paramètres → Base de
  données*).

### Wallbox
**(menu : Wallbox)** — Si vous avez connecté une wallbox (voir [Intégrations](#8-les-intégrations-en-détail)),
vous y voyez ses données **en direct** (puissance, énergie), le **récapitulatif** et la liste des **sessions**,
et éventuellement les **contrôles** (ex. courant maximal) si votre wallbox les expose via Home Assistant.


Quand ta voiture **n'est pas branchée**, la carte le dit par son nom — *« C10 non connectée »* —
car une autre voiture peut être branchée sur la wallbox, et ces valeurs en direct ne seraient pas les
tiennes. La tuile du coût s'appelle **Dernière recharge à domicile** : une recharge n'est tarifée
qu'une fois terminée, donc ce chiffre n'est jamais la session en cours.

> Dans Mate, « domicile » veut dire **wallbox ou prise domestique** : une recharge peut porter cette
> étiquette sans que ta wallbox y soit pour quelque chose.

### Santé de la batterie
**(menu : Santé batterie)** — Une **estimation de l'état de santé (SoH)** de la batterie : combien de capacité
utilisable il reste par rapport au neuf. Pour chaque recharge, Mate divise l'énergie qu'il a **mesurée**
entrant dans le pack (tension × courant, intégrée sur la session) par le pourcentage que cette recharge a
ajouté. Ce rapport est une estimation de la capacité du pack entier, et son évolution dans le temps — ou sur
les kilomètres, au choix — c'est le vieillissement.

Trois points sur la façon dont c'est calculé, car ils changent le sens du chiffre.


- **Un silence de la voiture ne vieillit plus la batterie 🆕** (#241) — la capacité se mesure comme
  l'énergie rapportée au SoC qui est monté. Là où la voiture cesse de communiquer plus d'un quart
  d'heure, cette énergie n'est délibérément pas comptée (personne ne sait ce qu'a fait le chargeur
  entre-temps), et **le SoC de ce même passage n'est désormais plus compté non plus**. Avant, une
  recharge avec une heure de silence pouvait afficher 81 % alors que la batterie était à 100 %.
- **Rien ne change sur une connexion normale.** Là où la voiture communique comme d'habitude les
  chiffres sont identiques au dixième ; seules bougent les recharges qui avaient de vrais trous —
  vers le haut, là où elles devaient être.
- **Le calcul s'arrête à 95 %.** Sur un pack LFP la tension varie très peu au milieu de la plage : le BMS
  **compte** la charge au lieu de la lire, et il dérive ; près du haut la courbe remonte enfin et le BMS
  **se recale**, ajoutant des points de pourcentage qu'aucune énergie n'a payés. Les compter ferait paraître
  le pack plus petit, et surtout sur un petit appoint jusqu'à 100 %, où ils représentent l'essentiel de la
  montée. Le calcul s'arrête donc à 95 % : la recharge compte quand même, seule sa dernière portion est
  laissée de côté.
- **Les grosses recharges pèsent davantage, proportionnellement.** Le chiffre principal additionne l'énergie
  et le pourcentage des recharges récentes au lieu d'en faire une moyenne une par une : une recharge ayant
  couvert 50 points pèse environ quatre fois plus qu'une de 13. Et rien n'est écarté pour y parvenir.
- **Les recharges à froid sont affichées mais exclues** — une LFP lit bas quand elle est froide — tout comme
  celles parties presque à vide ou celles où le BMS fait un saut.

**Le chiffre est accompagné d'un ± , et c'est la partie honnête.** C'est la **dispersion** des recharges qui
sont derrière, pas une exactitude : l'énergie est mesurée, mais le pourcentage qui la divise est un nombre
que le BMS a compté, et ce nombre dérive. Une fourchette étroite signifie que vos recharges s'accordent entre
elles, pas que le pack fait certainement cette taille. Avec une seule recharge, le ± ne s'affiche pas du
tout : une mesure n'a pas de dispersion à rapporter.

C'est donc une **estimation** — pas un diagnostic de laboratoire — et elle se stabilise à mesure que les
recharges s'accumulent.

**Dernière charge à 100 %.** En haut de la page : la dernière charge terminée à 100 %, avec son jour,
il y a combien de jours et où, nommée comme sur *Recharges*. Une charge arrêtée à 99,9 % n'en est pas
une. Une batterie LFP est chargée à 100 % de temps en temps pour que ses cellules s'équilibrent et que
son niveau soit bien mesuré ; la fréquence vous revient, la page ne fixe pas de seuil (D#490, @Tommy73LMB05).

### Rapports
**(menu : Rapports)** — Une synthèse **mois par mois** : combien vous avez roulé, combien d'énergie vous
avez consommée et rechargée, combien vous avez dépensé. Pratique pour suivre l'évolution. Il porte
aussi les cartes **consommation officielle** (Aujourd'hui / Cette semaine / Ce mois-ci) du cloud.

Il s'ouvre toujours sur le **mois en cours**, même le 1er sans un seul kilomètre : un mois vide le
dit, au lieu de vous montrer sans rien signaler celui d'avant. Et sur un mois encore vide, aucune
comparaison avec le précédent n'apparaît — chaque case afficherait −100 %, ce qui décrit le
calendrier et non votre conduite.

**D'où vient la consommation, et quand Mate la remplace.** *Consommation moyenne* et *Conso
totale* sont normalement le total officiel de la voiture pour ce mois. Ce total n'est complet que
dans la mesure où la liaison de votre voiture l'a été : si la voiture n'a pas pu joindre le cloud
pendant un trajet, ce trajet n'y figure pas. Quand le total revient très en dessous de la somme des
trajets que Mate a enregistrés pour le même mois, Mate affiche **son propre chiffre** — celui de la
page Trajets — et l'indique sous la case. La répartition Conduite / Clim / Autre reste celle de la
voiture, avec une ligne précisant qu'elle ne couvre que la partie arrivée au cloud.

### Prix de recharge
**(menu : Prix de recharge)** — Ici, vous définissez **combien vous payez l'énergie**, afin que Mate puisse
calculer les coûts. Vous pouvez définir un prix **pour chaque type** de recharge (Domicile, AC, Rapide, HPC)
et choisir entre :

- **Tarif fixe** (un seul €/kWh) ;
- **Plages horaires (TOU)** — des prix différents selon le jour de la semaine et la plage horaire (ex. F1/F2/F3,
  nuit moins chère).
- **Dynamique (capteur Home Assistant) 🆕** — Mate lit le prix depuis une entité qui **change au fil
  du temps** (Nordpool, Tibber, l'intégration de votre fournisseur) et le pondère sur la courbe de
  puissance de la session : une recharge à cheval sur un changement de prix est facturée à ce que
  chacune de ses parties a réellement coûté. Le **prix de secours** sert quand le capteur n'a rien à dire
  pour une recharge : Home Assistant garde dix jours d'historique par défaut. Tant qu'il n'y en a pas, la
  page montre le champ et prévient qu'une telle recharge resterait sans coût ; une fois enregistré, le
  champ se masque de nouveau.
- **kWh personnalisés (Home Assistant) 🆕** — utile quand le prix est fixe mais que **la part de la
  recharge que vous avez payée** ne l'est pas. Avec du solaire sur le toit, une partie seulement de
  la session vient du réseau, et ce partage n'est connu ni de la voiture ni du cloud : une aide
  (helper) Home Assistant, elle, le connaît. Choisissez l'entité qui contient les kWh à facturer ;
  à la fin de la recharge Mate la lit et la multiplie par votre prix fixe. **L'énergie que Mate
  annonce pour la recharge ne change pas** — elle reste celle arrivée dans la batterie ; votre
  chiffre ne sert qu'au coût. Si l'entité manque ou ne répond pas, la recharge revient au prix fixe
  sur les kWh mesurés.

- **kWh solaires (manuels) 🆕** — le même cas que ci-dessus, sans Home Assistant. Choisis-le si tu
  as du solaire et préfères saisir toi-même, recharge par recharge, combien de kWh sont venus de ton
  installation : Mate les soustrait de ce que la borne a mesuré et ne te facture que le reste. Un
  champ **☀️ Solaire** apparaît dans la ligne ouverte, sous l'énergie, et à côté s'affiche le
  calcul en toutes lettres — « 20,0 délivrés − 8,0 solaires = 12,0 payés » — pour qu'un nombre saisi
  à l'envers se voie tout de suite. Une valeur supérieure à ce que la borne a mesuré est refusée. Le
  champ n'apparaît que sur les recharges à domicile que la borne a réellement mesurées : sans cette
  mesure il n'y a rien à soustraire, et une ligne te le dit. **L'énergie que Mate annonce ne change
  pas** — elle reste celle mesurée ; ton nombre ne fait que le coût.

> Les trois dernières ne valent que pour les recharges à **Domicile** : une session publique est
> facturée par son opérateur, et une aide qui vous appartient n'a pas à lui donner un prix.

Le prix **Domicile** est celui qui alimente les coûts des recharges à domicile et, par ricochet, le coût des
trajets (calculé sur le prix « moyen » de l'énergie en batterie au moment du trajet).

> Les modifications de prix ne valent **que pour les recharges futures** : les coûts déjà calculés ne changent
> pas. Avec les plages horaires, vous pouvez aussi choisir *comment* répartir une session entre les plages —
> *Répartition précise* (sur la courbe de puissance réelle) ou *Heure de début* (toute la session à la plage
> où elle a démarré).

> **Plus de plafond sur le prix 🆕** — les champs refusaient toute valeur au-dessus de `9,99`, une
> limite qui ne convenait qu'aux tarifs en euros ou en dollars. L'Islande, le Japon, la Corée et la
> Hongrie facturent l'électricité en dizaines ou en centaines d'unités par kWh : saisissez le
> chiffre tel quel. La **couronne islandaise** figure dans la liste des devises, et tout montant
> affiche désormais **au moins deux décimales**, pour que rien ne soit arrondi à l'écran.

### Programmation
**(menu : Programmation)** — Les **programmations** de la voiture :

- **Recharge programmée** (et la **limite de charge**) ;
- **Climatisation programmée** — 5 préréglages (refroidir / chauffer / ventiler / dégivrer / auto) avec une
  heure de démarrage future ; vous pouvez les créer, les modifier et les annuler.

### Préparer le véhicule
**(menu : Préparer le véhicule)** — La fonction « **préparer la voiture en un geste** » : amène l'habitacle à
la température souhaitée (et les fonctions associées) **tout de suite** ou à une **heure programmée**. Vous
pouvez aussi tout éteindre.

**🆕 Automatique au démarrage** — Au lieu d'appuyer sur le bouton à chaque fois, vous pouvez laisser Mate
exécuter la préparation **tout seul dès que la voiture passe en Ready** (mise sous tension). Activez
**Automatique au démarrage**, choisissez une fois ce qu'elle doit faire — préréglage de climatisation et
température souhaitée, ouverture des vitres, **ventilation ou chauffage** des sièges conducteur/passager,
chauffage du volant et des rétroviseurs — puis enregistrez.

Vous pouvez ajouter une **condition facultative sur la température intérieure** : exécuter la préparation
**seulement si l'habitacle est supérieur à** une valeur (p. ex. pré-refroidir uniquement au-dessus de
25 °C) **ou seulement s'il est inférieur à** une autre (p. ex. préchauffer uniquement en dessous de 5 °C).
**Laissez la condition désactivée et elle s'exécute à chaque démarrage**, quelle que soit la température.
Deux choses à savoir : elle regarde la température **intérieure** (la voiture ne fournit pas l'extérieure)
et elle est décidée **une seule fois, à l'instant où vous démarrez la voiture** — donc si l'habitacle
change plus tard pendant le trajet, elle ne se relance pas une deuxième fois.

Elle s'exécute **une fois par démarrage** (elle ne se répète pas tant que vous restez allumé, ni pour un
trajet ultérieur dans la même session), ignore les brefs parasites du signal et ne se relance jamais
simplement parce que Mate a redémarré.

### Navigation
**(menu : Navigation)** — *Envoyer une destination au GPS de la voiture* et **trouver les bornes à proximité**.
La page comporte trois parties :

- **Destination** — saisissez une **adresse** (et, si besoin, la **ville**), appuyez sur **Rechercher** : la
  destination apparaît sur la carte et avec **🧭 Envoyer à la voiture** vous l'envoyez au GPS de bord. *La
  recherche par adresse nécessite une clé de géocodage* (voir [Paramètres → Recherche d'adresses](#7-paramètres)).
- **⚡ Bornes de recharge — « Trouver des bornes »** — recherche les **bornes publiques autour de la voiture**
  (en utilisant sa position GPS actuelle). Vous pouvez régler :
  - **Distance max.** — 500 m, 1, 2, **5 km** (par défaut) ou 10 km ;
  - **Résultats par page** — 25, 50 ou 100 ;
  - **Réseau / opérateur** (facultatif) — pour filtrer un exploitant précis (ex. Electra, Ionity, Enel X Way,
    Be Charge, Plenitude, A2A, Atlante, Ewiva, Tesla…).

  Les résultats apparaissent à la fois sous forme de **repères ⚡ sur la carte** et dans une **liste** en
  dessous, avec **nom, distance** et, là où c'est disponible, la **disponibilité en temps réel** (🟢/🔴
  « disponibles maintenant », p. ex. sur le réseau public italien). Touchez une borne dans la liste pour la
  **voir sur la carte**, et d'un clic vous pouvez l'**utiliser comme destination** puis l'envoyer à la voiture.
  Si rien ne se trouve dans le rayon choisi, Mate élargit et affiche **les plus proches**.

  > La recherche de bornes **ne nécessite pas de clés** (elle utilise des cartes ouvertes + une base de bornes
  > publiques) ; les clés facultatives dans *Paramètres → ⚡ Bornes de recharge* (OpenChargeMap, TomTom)
  > l'enrichissent. Il faut toutefois que la voiture ait une **position GPS** connue.
- **Position actuelle de la voiture** — l'adresse de la voiture et une carte avec son repère 🚗.

### Entretien
**(menu : Entretien)** — Les **échéances d'entretien** de votre voiture, basées sur le **programme officiel de
votre modèle** (T03, B05, B10, C10). Pour chaque intervention (ex. révision, liquide de frein, filtre
d'habitacle, pneus…), vous voyez deux barres d'approche : une pour les **kilomètres** et une pour le **temps**,
car c'est la première échéance atteinte qui compte.

- Vous pouvez **enregistrer une intervention** (« fait aujourd'hui à X km ») directement depuis la page :
  l'échéance suivante se recalcule.
- Pour une **voiture neuve** qui n'a pas encore d'historique, vous pouvez définir une **date/un kilométrage de
  référence** afin que les échéances partent de la livraison (« première révision dans… ») au lieu d'apparaître
  comme « jamais effectué ».
- La **date d'immatriculation / de livraison est désormais modifiable** : cliquez sur le **✏️** à côté de la
  date enregistrée pour corriger une erreur (la nouvelle valeur écrase l'ancienne).
- Les distances respectent l'unité choisie (km ou miles).
- **Carnet** (D#493, @DanielBrol) : **+ Ajouter** enregistre une entrée avec son type (pneus hiver
  montés, pneus été montés, modification, panne, dommage, autre), sa date, le compteur, le coût et une
  note. Un compteur laissé vide est celui que Mate a lu ce jour-là, ou le dernier jour avant avec un
  relevé. 🗑 supprime une entrée. Un entretien du programme prend aussi un coût. Les coûts restent sur
  cette page : ils ne s'ajoutent pas aux coûts des recharges.
- **Révision** (D#509, @VladimirB78) : **+ Enregistrer une révision** enregistre plusieurs opérations du
  programme faites lors d'une même visite : on les coche, puis on donne une seule fois la date, le
  compteur, le coût total et la note. Un compteur laissé vide est celui que Mate a lu ce jour-là. La
  révision est une entrée 🧰 du carnet avec ses opérations et le coût total ; chaque opération compte
  comme faite ce jour-là, donc sa prochaine échéance avance. 🗑 sur la révision la supprime avec ses
  opérations, après une confirmation.
- **Pneus été et hiver** : la carte 🛞 apparaît avec la première entrée de pneus du carnet. Elle montre
  le train monté, les kilomètres de cette saison et le total de chaque train. Chaque train compte depuis
  le jour où son entrée dit qu'il a été monté ; avant la première entrée aucun train n'est connu et rien
  n'est compté. Les jours sans relevé ne sont pas estimés : la distance va au jour du relevé suivant.
  *Kilomètres de chaque train avant Mate* ajoute ce que chaque train avait fait avant le premier relevé
  de Mate. Si vous utilisiez les deux jours fixes de la 5.0.0, Mate les a changés une fois en entrées,
  avec les mêmes totaux.

---

## 7. Paramètres

**(menu : ⚙️ Paramètres)** — La page est organisée en **fiches en accordéon** : vous en ouvrez une à la fois.
Elle est divisée en trois colonnes.

**Colonne 1 — Véhicule et conduite**

- **🌍 Langue et Devise** — langue de l'interface, devise des coûts, **unités** (métriques/impériales).
- **Véhicule** — modèle et VIN de votre voiture, et **avec quel compte Leapmotor cette instance se
  connecte**. Le compte compte si vous faites tourner Mate plus d'une fois — une deuxième instance, une
  de test, une par voiture : le modèle et le VIN décrivent la *voiture*, donc deux instances qui
  surveillaient la même voiture étaient auparavant impossibles à distinguer de l'intérieur. C'est aussi
  ici que se trouve le bouton **🔓 Se déconnecter**
  (logout) pour relier un autre compte : il efface *seulement* les identifiants enregistrés, **pas** vos
  trajets/recharges ni le certificat.
- **Batterie** — la **capacité** en kWh utilisée pour tous les calculs ; modifiable. Si Mate dispose d'une
  estimation « mesurée » à partir de vos données, il vous la propose.
- **Fréquence de relevé** — à quelle fréquence Mate lit l'état du cloud, avec deux curseurs : **Stationné**
  (10 s–5 min, 30 s par défaut) et **En conduite** (10–60 s, 10 s par défaut). Lire plus souvent ne décharge
  pas la voiture, mais génère plus de trafic vers le cloud.
- **Détection de charge** — le **seuil de courant** (en ampères) au-dessus duquel Mate considère qu'une
  « recharge est en cours ». À n'abaisser que si vous avez des recharges très lentes non détectées.

- **Type par défaut des nouvelles recharges : Toujours à la maison** — sans wallbox ni Home Assistant, rien n'indique à Mate où
  une recharge a eu lieu : chaque session naît sans type et doit être étiquetée à la main, soit
  beaucoup de clics identiques pour qui ne recharge qu'à domicile, parfois avec plusieurs appoints
  courts par jour. Avec cette option, une nouvelle recharge naît **Domicile** et reste modifiable
  pour la rare session publique. Cela ne vaut **que pour la suite** — vos recharges existantes ne
  bougent pas — et l'activation demande une confirmation explicite, pour qu'elle n'arrive jamais par
  accident.
- **Type par défaut des nouvelles recharges : Toujours en public 🆕** (5.11.0) — pour qui ne recharge jamais
  à la maison. Avec cette option, chaque nouvelle recharge est marquée **AC** ou **DC** à la fin, selon la
  puissance la plus haute atteinte, au prix de ce type. **HPC** est la catégorie de la borne et la voiture
  ne la communique pas : ces recharges sont marquées DC et se corrigent à la main, comme les gratuites et
  celles à la maison. Une recharge mesurée par votre wallbox reste à confirmer, de même qu'une recharge
  que Mate a reconstituée après une période hors ligne. Les recharges d'avant l'activation ne reçoivent ni
  type ni prix. Une seule des deux peut être active, et l'activation demande une confirmation.

**Colonne 2 — Intégrations**

- **ABRP** — envoi de la télémétrie à A Better Routeplanner (voir [§8](#8-les-intégrations-en-détail)).
- **Recherche d'adresses** — le service pour traduire les adresses ↔ coordonnées dans la page Navigation
  et nommer le départ et l'arrivée de vos trajets et le lieu de vos recharges (Geoapify *recommandé*,
  LocationIQ, TomTom). Nécessite une **clé** gratuite du service choisi ; sans elle, Mate utilise le service
  sans clé d'OpenStreetMap.
- **⚡ Bornes de recharge** — active les **noms des bornes** sur les recharges (📍) et accepte des clés
  optionnelles (OpenChargeMap, TomTom) pour enrichir la recherche. **Désactivé** par défaut.
- **Wallbox** — connectez votre wallbox pour les **coûts réels** et les éventuels contrôles (voir
  [§8](#8-les-intégrations-en-détail)).
- **MQTT → Home Assistant** — publie les données de la voiture comme entités dans Home Assistant (voir
  [§8](#8-les-intégrations-en-détail)).

**Colonne 3 — Données et maintenance**

- **🔐 Accès** — un mot de passe pour ouvrir Mate. Cela vaut la peine : sans lui, n'importe quoi sur votre
  réseau peut ouvrir Mate, et Mate peut ouvrir votre voiture.

  Sous l'**add-on Home Assistant**, le panneau ne le demande jamais, car l'ingress authentifie déjà
  chaque requête : là, le mot de passe est pour le **port 4000**, fermé tant que vous ne l'ouvrez pas
  dans la configuration de l'add-on. S'il est perdu, définissez-en un nouveau depuis le panneau Home
  Assistant ; ce qui suit sur `MATE_AUTH_PASSWORD` vaut pour Docker.

  Vous le saisissez **deux fois**, car il n'y a aucun moyen de le relire ensuite — il est stocké
  sous forme d'empreinte salée, jamais en clair. **Si vous le perdez**, vous n'êtes pas enfermé
  dehors pour autant : le champ *Nouveau mot de passe* ne demande pas l'ancien, donc depuis
  n'importe quel appareil encore connecté vous en définissez un nouveau. S'il n'y a plus aucun
  appareil connecté, la variable d'environnement `MATE_AUTH_PASSWORD` prend le dessus sur celui qui
  est enregistré : ajoutez-la au conteneur avec un nouveau mot de passe, redémarrez-le et
  connectez-vous avec. ⚠️ Elle prend le *dessus*, elle ne le remplace pas : l'empreinte oubliée
  reste dessous dans la base, et tant que la variable est définie, **Réglages → Accès** ne peut ni la
  modifier ni la supprimer. Gardez donc la variable : désormais c'est elle le mot de passe, et si
  vous la retirez, c'est de nouveau l'ancien, oublié, qui commande.

- **Base de données** — taille de la base et **conservation des positions** (rétention) : vous
  pouvez garder les points GPS « pour toujours » (par défaut) ou supprimer ceux de plus de
  6/12/18/24 mois pour économiser de l'espace. *Seules les positions sont élaguées* : les trajets
  (avec leur tracé et les relevés en route), recharges et courbes de charge restent.
  Les points d'un trajet encore en cours sont conservés jusqu'à ce qu'il se termine, car c'est d'eux
  que l'on tire sa fin.
- **Export / sauvegarde** — téléchargez les **trajets (CSV)**, les **recharges (CSV)** et une **sauvegarde de
  la base de données**. La sauvegarde arrive **compressée en gzip** (`leapmotor_mate.db.gz`) 🆕,
  envoyée par morceaux pour qu'une grande base n'ait jamais à tenir entière en mémoire. La
  restauration accepte **aussi bien** le fichier compressé **qu'un** `.db` enregistré avant ce
  changement : rien de ce que vous avez déjà ne cesse de fonctionner — et un fichier plus petit est
  plus facile à conserver ou à synchroniser là où vous sauvegardez.
- **Sauvegarde automatique** — une fois par jour, à partir de l'heure choisie, une copie datée de la base
  dans un dossier de votre choix ; les plus récentes sont conservées (14 par défaut). *Sauvegarder
  maintenant* en écrit une tout de suite. Quel dossier :
  - **Add-on Home Assistant** : un dossier dans `/data` ou `/share`. Pour un NAS, ajoutez-le à Home
    Assistant comme stockage réseau avec l'usage *Share* : il apparaît dans `/share` sous le nom que vous
    lui donnez, donc `/share/NAS/mate` est un dossier sur le NAS. `/data/backup` ne quitte la machine
    qu'avec les sauvegardes de Home Assistant, si elles incluent l'add-on.
  - **Docker** : un dossier sur un volume monté, par son chemin dans le conteneur
    (`-v /srv/mate-backup:/backup`, puis `/backup`).
  - **MateDesktop** : n'importe quel dossier de l'ordinateur, même envoyé par un client de synchronisation.

  Un dossier à l'intérieur du conteneur est refusé : la sauvegarde disparaîtrait quand le conteneur est
  recréé, ce que fait chaque mise à jour.
  Mate prépare la copie à côté de sa base, puis place le fichier terminé dans le dossier : pendant la
  sauvegarde, son disque doit avoir de la place pour une seconde copie de la base.
- **🩺 Diagnostic** — une photographie du système (version, modèle, comptages, dernier relevé, intégrations
  actives), la possibilité de **voir les journaux** (poller/web) et surtout de **télécharger un paquet de
  diagnostic** en cochant les parties voulues (infos, journal poller, journal web, **signaux bruts**). Le
  paquet est **déjà nettoyé** des données sensibles : **GPS retiré** et VIN/secrets masqués, donc il est sûr à
  joindre quand vous demandez de l'aide. La ligne des intégrations indique séparément l'**interrupteur
  wallbox** et **Home Assistant** : le premier dit si la fonction est cochée, le second seulement si Mate
  arrive à joindre HA. Il y a aussi une **analyse des recharges manquées** pendant que la voiture dormait.

  🆕 **Les curseurs qui changent le comportement de Mate demandent maintenant un Enregistrer.**
  Cadence des relevés, détection de recharge, seuils avancés : ils s'enregistraient dès qu'on
  lâchait le curseur, donc un doigt passant dessus en faisant défiler la page le modifiait sans
  rien demander. Le curseur bouge toujours librement ; rien n'est écrit tant que vous n'avez pas
  validé. **Et chaque modification de ce type est enregistrée** — quand, de quoi à quoi — et
  apparaît dans le paquet, donc « ça a changé tout seul » devient vérifiable.

  🆕 Le paquet emporte désormais aussi **les lignes elles-mêmes** — les recharges et les trajets des
  deux dernières semaines, directement depuis la base — et une section qui liste **chaque fois que la
  batterie s'est remplie à l'arrêt**, avec ce que Mate voyait à ce moment-là : si le câble s'était
  déclaré, si Mate avait conclu qu'il chargeait, le courant, et si les données arrivaient fraîches ou
  si le cloud répétait une vieille lecture. Rien de nouveau vous concernant : c'est ce que Mate
  enregistrait déjà, enfin écrit là où le support peut le lire. Toujours sans positions.
- **⚙️ Avancé** — des paramètres fins pour utilisateurs expérimentés : seuil minimal pour **reconstruire** une
  recharge manquée, seuil de la **décharge à l'arrêt (vampire drain)**, seuil kW pour distinguer le **DC**, et
  température minimale pour le calcul de la **santé batterie**. Il y a un bouton pour **réinitialiser les
  valeurs par défaut**.

> 🆕 Quand une nouvelle fonction arrive, sa fiche peut afficher un badge **Nouveau** tant que vous ne l'avez
> pas ouverte la première fois.

---

## 8. Les intégrations en détail

Toutes les intégrations sont **facultatives** et **désactivées** par défaut. Elles se configurent depuis les
**Paramètres**.

### Wallbox (pour les coûts réels de recharge)
En connectant votre wallbox, Mate utilise l'**énergie réellement délivrée** (côté courant alternatif) pour
calculer le coût des recharges à domicile, au lieu de l'estimer à partir de la variation de pourcentage.

Mate lit la wallbox **à travers Home Assistant** :

1. Dans *Paramètres → Wallbox*, activez **Wallbox présente**.
2. **Si vous utilisez le module complémentaire de Home Assistant**, Mate peut atteindre HA tout seul : pas
   besoin de saisir d'adresse ni de jeton.
3. **Si vous utilisez Mate en Docker autonome**, saisissez l'**URL de Home Assistant** (ex.
   `http://192.168.1.10:8123`) et un **jeton d'accès longue durée** de HA, puis appuyez sur **Tester la
   connexion**.
4. Avec les **mots-clés**, vous pouvez aider Mate à reconnaître les bonnes entités de votre wallbox (ex.
   `wallbox, charger, evse, keba, pulsar`). Certaines wallbox connues (ex. V2C Trydan) sont reconnues
   automatiquement ; les entités « pièges » (solaire/maison) sont exclues.
5. Ouvrez la liste des entités pour vérifier que Mate a bien accroché les bons capteurs d'**énergie/puissance**.
6. Option **« domicile automatique »** : assigne automatiquement l'étiquette **Domicile** aux recharges
   effectuées sur votre wallbox.

### ABRP (A Better Routeplanner)
Envoie la télémétrie de la voiture à ABRP pour la planification d'itinéraires en temps réel.

1. Dans *Paramètres → ABRP*, activez **Activé**.
2. Collez votre **jeton** ABRP (vous le trouvez dans les réglages « generic »/télémétrie de votre compte
   ABRP).
3. Enregistrez. L'état de l'intégration apparaît dans l'en-tête de la fiche.

### MQTT → Home Assistant
Publie l'état de la voiture (charge, autonomie, position, portes, état de charge…) sous forme d'**entités dans
Home Assistant**, avec **auto-discovery**. Vous pouvez aussi **commander** la voiture depuis les entités de HA — y compris une **limite de charge** (`number` modifiable) pour régler le SoC cible et une entité **Programmation de charge** (`text` modifiable) qui accepte un plan JSON pensé pour les automatisations (`{"start":"23:00","soc":90}` — chaque champ est optionnel, et ce que vous omettez reste inchangé). Les réglages de climatisation sont également exposés : **Vitesse de ventilation** (`number` modifiable, 1–7, ou plus si la voiture en a plus, p. ex. 1–9), **Recyclage** (`switch` modifiable) et **Mode climatisation** (capteur : AUTO / Refroidissement / Chauffage / Ventilation). Quatre entités V2L en lecture seule sont aussi publiées : **`V2L Active`** (binary sensor), **`V2L Power`** (W) et **`V2L Session Energy`** (Wh), qui sont l'estimation de ce qui arrive à l'appareil, et **`V2L Battery Energy`** (Wh), ce qui est sorti de la batterie pendant la session, ainsi qu'un binary sensor **`Ready`** qui s'allume dès que la voiture est sous tension — avant qu'elle ne roule, c'est-à-dire tant qu'une automatisation a encore le temps d'agir. Un capteur **`Sunshade Position`** indique de combien le pare-soleil est ouvert, en % (0 = fermé) ; le binary sensor **`Sunshade`** reste tel quel, allumé dès la moindre ouverture. Sur une voiture à prolongateur d'autonomie, trois capteurs de carburant : **`Fuel Level`** (%), **`Fuel Volume`** (L, les litres comptés par la voiture) et **`Fuel Range`** (km sur le seul carburant) ; un réservoir vide vaut 0, et une voiture 100 % électrique ne les reçoit pas. Les quatre nombres de la tendance de la consommation avec la température (voir *Statistiques*) sont les capteurs **`Consumption Trend a`**, **`b`**, **`c`**, **`d`** (kWh/100 km, avec T en °C), et sur une voiture à prolongateur d'autonomie **`Fuel Trend a`**…**`d`** (L/100 km) ; ils ne sont pas arrondis, et leurs attributs donnent `t_min` et `t_max`, les températures sur lesquelles la courbe est calculée (en dehors, c'est une supposition), `n` trajets et `r2`. Ils sont recalculés toutes les 5 minutes, et valent inconnu, jamais 0, tant qu'il n'y a pas de courbe.

Les entités que **votre** voiture ne prend pas en charge ne vous restent pas sur les bras : celles que le
modèle n'a pas (sièges chauffants, volant…) ne sont jamais créées, et une **entité de température** dont le
capteur n'a jamais été rapporté par la voiture est **supprimée** — pas laissée sur `unknown` pour toujours.
La suppression arrive quand arrivent les preuves (environ une demi-heure de mises à jour), sans redémarrage,
et si le capteur se met à répondre l'entité **revient**.

Deux autres entités sont arrivées récemment 🆕 : **Puissance climatisation**, les watts que la
climatisation consomme (une automatisation voit ainsi l'habitacle en train d'être chauffé ou
refroidi), et **Température extérieure**, celle de l'air d'après la météo — cette dernière uniquement
lorsque l'interrupteur correspondant est activé (voir *Aperçu*).

Et une de plus 🆕 : **Avis de mise à jour OTA**, allumée lorsqu'un message de mise à jour logicielle
se trouve dans la boîte de réception de votre compte Leapmotor, avec le titre et la date du message
en attributs — de quoi permettre à une automatisation de vous prévenir. À lire pour ce qu'elle est :
la boîte appartient au **compte**, donc avec deux voitures le même avis apparaît sur les deux, et
elle indique qu'un message est arrivé, pas que votre voiture a une mise à jour en attente. Leapmotor
ne publie aucun état de mise à jour, il n'y a donc pas de numéro de version à afficher.

1. Préparez un **broker MQTT** (généralement le module complémentaire *Mosquitto* dans Home Assistant).
2. Dans *Paramètres → MQTT*, activez **Activé** et renseignez :
   - **Broker** (ex. `192.168.1.10` ou `core-mosquitto`) et **Port** (par défaut `1883`) ;
   - **Utilisateur** et **Mot de passe** du broker ;
   - **Préfixe** des topics (par défaut `leapmotor`) ;
   - options : **Discovery** (recommandée), **TLS** et **TLS non sécurisé** si vous utilisez des certificats
     auto-signés.
3. Appuyez sur **Tester la connexion** pour vérifier la connexion, puis **Enregistrer**. En quelques secondes,
   les entités apparaissent dans Home Assistant.

> Pour les commandes via MQTT, la voiture exige tout de même le PIN : Mate l'utilise automatiquement avec les
> identifiants enregistrés.

---

**Si vous avez plusieurs Mate sur le même broker 🆕** — l'add-on normal et celui BetaTester, par
exemple — donnez à chacun un **préfixe de topic différent** (*Paramètres → MQTT*). Avec le même
préfixe et la même voiture, Home Assistant ne voit qu'**un seul appareil** : le second semble ne pas
fonctionner, et surtout **chaque commande part deux fois**. Mate le détecte désormais et le signale ;
la version BetaTester se déplace d'elle-même, la version normale ne bouge jamais.

## 9. Mode démo

La **démo** sert à essayer Mate sans voiture et sans compte : elle démarre avec **un mois de données fictives
mais réalistes**. Vous pouvez l'activer de deux manières :

- depuis l'assistant de premier démarrage, bouton **🧪 Essayer la démo** ;
- ou en lançant le conteneur avec la variable `MATE_DEMO=1`.

En démo : les données sont ouvertement fictives (badge **DEMO**), les commandes sont **simulées** (aucune
voiture n'est contactée) et une bannière en haut reste toujours visible avec le bouton pour **quitter**. En
sortant, Mate revient à la configuration normale.

---

## 10. Questions fréquentes et résolution des problèmes

**La voiture passe souvent « hors ligne » / je vois « Token non valide » en continu.**
C'est presque toujours parce que le **même compte Leapmotor est utilisé ailleurs** (application officielle, une
autre intégration, une seconde instance de Mate). Utilisez un **compte dédié uniquement à Mate** et **changez
son mot de passe** en ne l'utilisant qu'ici (ainsi l'autre client est expulsé et ne revient pas). Voir
[prérequis](#2-avant-de-commencer--les-prérequis).

**Mate indique « incorrect account or password », mais l'application se connecte.**
L'application Leapmotor peut ne garder que les 16 premiers caractères d'un mot de passe et ignorer le
reste sans avertir. Si le vôtre est plus long et que vous l'avez saisi ou collé dans l'application,
essayez dans Mate uniquement ses 16 premiers caractères. Sinon, vérifiez que l'e-mail est bien celui
du compte, sans caractère en trop.

**Une commande donne « timeout » / un avis ambre.**
Ce n'est (généralement) pas un problème de Mate. Les commandes sont en *temps réel* et dépendent de la
**joignabilité de la voiture** (couverture, veille). Mate réessaie et souvent la commande aboutit quand même.
L'indicateur **« Réactivité voiture »** dans l'Aperçu vous donne une idée de la situation.

**Il manque des trajets ou des km après une période hors ligne.**
Quand la voiture était injoignable, certaines données peuvent ne pas avoir été enregistrées. Les recharges
survenues « pendant le sommeil » sont en général **reconstruites** à partir du saut de charge ; pour les km
perdus, il n'est pas toujours possible de les récupérer. L'**analyse des recharges manquées** (Paramètres →
Diagnostic) aide à retrouver les recharges non enregistrées.

**Je vois une recharge étrange / un coût absurde.**
Mate dispose de protections contre les valeurs impossibles (ex. compteurs de wallbox qui rapportent le total
cumulé à vie). Le cas inverse est couvert aussi : si le compteur de la wallbox **s'arrête** en cours de recharge
alors que la voiture continue de tirer du courant, Mate cesse de se fier à son total pour cette session et
facture sur l'énergie arrivée à la batterie — le total du compteur serait amputé de tout ce qu'il a manqué
pendant l'arrêt. Un troisième cas s'y ajoute : si une recharge reste ouverte plus de dix minutes **sans qu'aucune lecture du compteur soit faite** — Home Assistant éteint, Mate redémarré en cours de recharge —, le total n'est pas non plus une mesure de cette recharge, et il se passe la même chose. (Le compteur continue d'être lu pendant que le cloud **de la voiture** ne répond pas : il est chez vous, pas derrière lui.) Et un rendement supérieur à 100 % est impossible, il n'est donc jamais affiché.
Si une recharge publique a un tarif compliqué, saisissez le total payé dans **✎ Manuel**, en bas du
menu de son type.

**Le graphique de décharge à l'arrêt (vampire drain) est vide.**
Il faut au moins un **arrêt long** avec une baisse de charge mesurable au cours des derniers jours. Si la
voiture est toujours en charge ou dort à l'arrêt, il se peut qu'il n'y ait pas assez de matière. Mate capte
aussi la baisse qui ne se « révèle » qu'au réveil.
Une autre cause fréquente est le **seuil de la décharge à l'arrêt** dans *Paramètres → Avancé* : si vous l'avez
relevé au-dessus des baisses réelles de votre voiture, le graphique ne dessine rien. Ramenez-le vers **0,2**
(ou appuyez sur **Réinitialiser**) et les fenêtres réapparaissent. Depuis la **v1.22.4**, la page vous le dit
explicitement — elle affiche tout de même la valeur typique et un avis « sous votre seuil » au lieu de sembler
vide.
Depuis la **v3.10.5**, le graphique est aussi suivi du **dernier arrêt écarté**, avec sa durée, sa baisse et le
motif : un graphique qui n'avance plus depuis des jours ne ressemble donc plus à une panne. Le plus souvent, le
motif est que la voiture a perdu **0,1 %**, soit un seul cran de son capteur de charge : en dessous, une baisse
ne se distingue pas du bruit, et Mate préfère ne rien dessiner plutôt qu'un chiffre inventé.

**J'ai une Leapmotor REEV (hybride avec prolongateur d'autonomie).**
Prise en charge depuis la **4.7.0**, dans la version ordinaire : la page REEV, le carburant par trajet
et par période, et les packs de batterie REEV de l'assistant. La version BetaTester n'est plus
nécessaire pour cela.
Le chiffre du carburant est celui de la voiture elle-même, tiré de l'historique par trajet de
Leapmotor — le même nombre que celui affiché par l'application officielle. Là où le cloud n'a aucun
enregistrement d'un trajet, Mate calcule les litres à partir du réservoir, et chaque chiffre dit
lequel des deux est à l'écran. La fenêtre du cloud est d'environ 28 jours : sur un historique long,
les trajets les plus anciens lisent donc la réponse du réservoir, qui mesure environ 20 % de moins.
Un trajet qui n'a rien brûlé affiche `0 L` avec *tout électrique* à côté, ce qui n'est pas la même
chose qu'un trajet dont le réservoir n'a pas pu être lu : celui-là reste vide.
Sur un prolongateur d'autonomie, la **régénération** n'est pas affichée, car un générateur qui
recharge la batterie pendant que vous roulez ne se distingue pas d'un freinage.
Vous utilisez déjà la version BetaTester ? Vous n'êtes pas obligé de changer, elle continue de
fonctionner. Si vous le souhaitez, c'est une sauvegarde et une restauration, dans cet ordre :
[De la version BetaTester à la version officielle](BETA-TO-OFFICIAL.md).

**Mate ne reçoit aucune donnée, et j'ai un pare-feu (Synology ou autre).**
Mate n'a jamais besoin d'être joignable depuis l'extérieur. La seule règle **entrante** dont il a
besoin est le port TCP **4001** depuis votre propre réseau, pour que vous puissiez ouvrir la page.
Tout le reste est **sortant** : DNS sur le port 53, puis HTTPS sur le 443 vers
`app-gw-global-master.leapmotor-international.de` et `appgateway.leapmotor-international.de` — le
même répartiteur de charge chez AWS Francfort, dont les adresses tournent : autorisez les noms ou la
région, et ne figez jamais les adresses du jour.
C'est pourquoi ajouter des ports ou des pays au profil du pare-feu ne change rien : ces règles
décrivent les connexions **entrantes**, et les réponses du cloud reviennent sur une connexion que
Mate a ouverte lui-même. Ce qui le bloque, c'est la règle « tout refuser » finale du profil,
appliquée au trafic qui sort du pont Docker.
Sur un Synology, ce qui a fonctionné
([#384](https://github.com/ProtossBlaster/leapmotor-mate/issues/384)) : lisez le réseau du conteneur
— sa passerelle et son adresse, par exemple `172.28.0.1` et `172.28.0.2` — puis créez une règle
autorisant **tous les ports** pour toute cette plage (`172.28.0.1` à `172.28.255.254`) et placez-la
**tout en haut**, au-dessus des autres. Le reste du profil, « tout refuser » compris, peut rester
tel quel.
Depuis la **4.7.18**, une connexion en échec se termine par un mot, dans le journal et sur la page de
configuration — `dns_failure`, `connection_refused`, `timeout`, `network_unreachable`… — qui dit d'un
coup d'œil si la machine n'arrive pas à résoudre le nom ou à joindre l'adresse. Depuis la **4.8.0**,
ce mot n'est plus masqué par le message de Mate « login temporarily deferred ».

**Je ne suis pas en Europe.**
Pour le moment, Mate ne fonctionne qu'avec le cloud Leapmotor **européen**. Les comptes sur des serveurs
d'autres régions ne parviennent pas à se connecter.

**Comment faire une sauvegarde ?**
Depuis *Paramètres → Export/sauvegarde*, vous téléchargez la base de données (et les CSV). Conservez la base de
données **avec sa `secret.key`**.

---

## 11. Glossaire

- **SoC** (*State of Charge*) — pourcentage de charge de la batterie.
- **SoH** (*State of Health*) — état de santé de la batterie : capacité restante par rapport au neuf.
- **AC / DC** — courant alternatif (recharge lente, à domicile/bornes AC) / continu (recharge rapide et
  ultra-rapide).
- **Domicile / AC / Rapide (FAST) / HPC / Gratuit** — les types de recharge que Mate reconnaît ou que vous
  pouvez assigner ; une recharge sans type se lit **✎ Manuel** si vous avez saisi son prix,
  **❓ À confirmer** sinon ; « HPC » est la recharge à très haute puissance.
- **TOU** (*Time-of-Use*) — tarif à **plages horaires** (prix différents selon le jour/l'heure).
- **Régén** — énergie **récupérée** au freinage/au lâcher de l'accélérateur et remise en batterie.
- **Vampire drain** — ce que la voiture consomme **complètement éteinte**, mesuré de l'extinction au
  prochain démarrage. **Inclut le chauffage/refroidissement voiture éteinte** (par conception : voiture
  éteinte → compté comme décharge). Le ralenti voiture *allumée* (à l'arrêt, moteur/clim. actif) n'y entre pas.
- **Polling** — la lecture périodique de l'état de la voiture depuis le cloud (ne décharge pas la voiture).
- **Wallbox** — votre station de recharge domestique.
- **Poller / Web** — les deux composants internes de Mate : le *poller* collecte les données, le *web* affiche
  l'interface. Pour vous, utilisateur, c'est un détail : ils travaillent ensemble.
- **VIN** — le numéro de châssis de la voiture ; il identifie de façon unique votre véhicule.
- **PIN d'opération** — le PIN à 4 chiffres de la voiture, réglé sur la voiture et nécessaire pour
  autoriser les commandes à distance.

---

> 📌 **Note de maintenance du manuel.** Ce document décrit la version **v3.11.0**. Quand quelque chose de
> visible par l'utilisateur change (une nouvelle page, une option, un flux), mettez à jour la section
> correspondante et la ligne de version en haut. Il est conçu comme base pour les traductions (EN/FR/DE) : la
> structure est volontairement la même que celle de l'interface.
