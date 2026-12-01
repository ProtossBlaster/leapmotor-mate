"""Maintenance schedule — load per-model factory service packs and compute
due/overdue status from the live odometer + a delivery baseline + the user's log.

Packs are static JSON in maintenance_packs/, keyed STRICTLY by car_type (no merge,
no cross-model fallback — each car shows ONLY its own validated programme). The only
stateful part is the maintenance_logs table (when each service was last done) plus
two settings: maint_baseline_date / maint_baseline_km (the car's start of service).

Distances are stored/computed in km (the DB is always metric — see units.py) and
converted to the user's unit (mi for UK/US) only for display + form input.
"""
import calendar
import json
import math
import re
import sqlite3
from datetime import date, datetime
from pathlib import Path
from typing import Optional

import db_reader
import units

PACKS_DIR = Path(__file__).parent / "maintenance_packs"
SOON_KM = 2000           # within this many km of due → "due soon"
SOON_DAYS = 30           # within this many days of due → "due soon"
_DAYS_PER_MONTH = 30.44

# ── Localisation (self-contained; chrome nav label lives in i18n.py) ──────────
# Item + category + phrase strings for en/it/fr/de/pt-PT/pl/nl/es/cs/hr; a missing key falls back to en.
_LABELS = {
    "brake_fluid_replace":   {"en": "Brake fluid — replace",        "it": "Liquido freni — sostituzione",        "fr": "Liquide de frein — remplacer",            "de": "Bremsflüssigkeit — wechseln", "pt-PT": "Líquido dos travões — substituição", "pl": "Płyn hamulcowy — wymiana", "nl": "Remvloeistof — vervangen", "es": "Líquido de frenos — sustitución", "cs": "Brzdová kapalina — výměna", "hr": "Kočiona tekućina — zamjena"},
    "brake_fluid_inspect":   {"en": "Brake fluid level — check",    "it": "Livello liquido freni — controllo",    "fr": "Niveau de liquide de frein — vérifier",   "de": "Bremsflüssigkeitsstand — prüfen", "pt-PT": "Nível do líquido dos travões — verificação", "pl": "Poziom płynu hamulcowego — kontrola", "nl": "Remvloeistofpeil — controleren", "es": "Nivel del líquido de frenos — comprobación", "cs": "Hladina brzdové kapaliny — kontrola", "hr": "Razina kočione tekućine — provjera"},
    "brake_pads_inspect":    {"en": "Brake pads — check",           "it": "Pastiglie freni — controllo",          "fr": "Plaquettes de frein — vérifier",          "de": "Bremsbeläge — prüfen", "pt-PT": "Pastilhas dos travões — verificação", "pl": "Klocki hamulcowe — kontrola", "nl": "Remblokken — controleren", "es": "Pastillas de freno — comprobación", "cs": "Brzdové destičky — kontrola", "hr": "Kočione pločice — provjera"},
    "brake_discs_inspect":   {"en": "Brake discs — check",          "it": "Dischi freni — controllo",             "fr": "Disques de frein — vérifier",             "de": "Bremsscheiben — prüfen", "pt-PT": "Discos dos travões — verificação", "pl": "Tarcze hamulcowe — kontrola", "nl": "Remschijven — controleren", "es": "Discos de freno — comprobación", "cs": "Brzdové kotouče — kontrola", "hr": "Kočioni diskovi — provjera"},
    "brake_hoses_inspect":   {"en": "Brake hoses & lines — check",  "it": "Tubi freni — controllo",               "fr": "Durites & conduites de frein — vérifier", "de": "Bremsschläuche & -leitungen — prüfen", "pt-PT": "Tubos e linhas dos travões — verificação", "pl": "Przewody hamulcowe — kontrola", "nl": "Remslangen en -leidingen — controleren", "es": "Latiguillos y tubos de freno — comprobación", "cs": "Brzdové hadice a potrubí — kontrola", "hr": "Kočiona crijeva i vodovi — provjera"},
    "cabin_filter_replace":  {"en": "Cabin (A/C) filter — replace", "it": "Filtro abitacolo (A/C) — sostituzione","fr": "Filtre d'habitacle (clim) — remplacer",   "de": "Innenraumfilter (Klima) — wechseln", "pt-PT": "Filtro do habitáculo (A/C) — substituição", "pl": "Filtr kabinowy (klimatyzacja) — wymiana", "nl": "Interieurfilter (airco) — vervangen", "es": "Filtro de habitáculo (A/A) — sustitución", "cs": "Kabinový filtr (klimatizace) — výměna", "hr": "Filtar kabine (klima) — zamjena"},
    "coolant_replace":       {"en": "Coolant — replace",            "it": "Refrigerante — sostituzione",          "fr": "Liquide de refroidissement — remplacer",  "de": "Kühlmittel — wechseln", "pt-PT": "Líquido de refrigeração — substituição", "pl": "Płyn chłodniczy — wymiana", "nl": "Koelvloeistof — vervangen", "es": "Líquido refrigerante — sustitución", "cs": "Chladicí kapalina — výměna", "hr": "Rashladna tekućina — zamjena"},
    "coolant_inspect":       {"en": "Coolant level — check",        "it": "Livello refrigerante — controllo",     "fr": "Niveau de refroidissement — vérifier",    "de": "Kühlmittelstand — prüfen", "pt-PT": "Nível do líquido de refrigeração — verificação", "pl": "Poziom płynu chłodniczego — kontrola", "nl": "Koelvloeistofpeil — controleren", "es": "Nivel del líquido refrigerante — comprobación", "cs": "Hladina chladicí kapaliny — kontrola", "hr": "Razina rashladne tekućine — provjera"},
    "reducer_oil_replace":   {"en": "Reducer (gearbox) oil — replace", "it": "Olio riduttore — sostituzione",     "fr": "Huile du réducteur — remplacer",          "de": "Reduktoröl — wechseln", "pt-PT": "Óleo do redutor (caixa) — substituição", "pl": "Olej przekładni — wymiana", "nl": "Olie reductiekast — vervangen", "es": "Aceite del reductor — sustitución", "cs": "Olej v reduktoru (převodovce) — výměna", "hr": "Ulje reduktora (mjenjača) — zamjena"},
    "reducer_filter_replace":{"en": "Reducer filter — replace",     "it": "Filtro riduttore — sostituzione",      "fr": "Filtre du réducteur — remplacer",         "de": "Reduktorfilter — wechseln", "pt-PT": "Filtro do redutor — substituição", "pl": "Filtr przekładni — wymiana", "nl": "Filter reductiekast — vervangen", "es": "Filtro del reductor — sustitución", "cs": "Filtr reduktoru — výměna", "hr": "Filtar reduktora — zamjena"},
    "tire_replace":          {"en": "Tires — replace",              "it": "Pneumatici — sostituzione",            "fr": "Pneus — remplacer",                       "de": "Reifen — wechseln", "pt-PT": "Pneus — substituição", "pl": "Opony — wymiana", "nl": "Banden — vervangen", "es": "Neumáticos — sustitución", "cs": "Pneumatiky — výměna", "hr": "Gume — zamjena"},
    "tire_rotation":         {"en": "Tire rotation",                "it": "Rotazione pneumatici",                 "fr": "Permutation des pneus",                   "de": "Reifenrotation", "pt-PT": "Rotação dos pneus", "pl": "Rotacja opon", "nl": "Banden wisselen", "es": "Rotación de los neumáticos", "cs": "Přehození pneumatik", "hr": "Rotacija guma"},
    "tire_inspect":          {"en": "Tires — pressure & tread",     "it": "Pneumatici — pressione e battistrada", "fr": "Pneus — pression & usure",                "de": "Reifen — Druck & Profil", "pt-PT": "Pneus — pressão e piso", "pl": "Opony — ciśnienie i bieżnik", "nl": "Banden — spanning en profiel", "es": "Neumáticos — presión y dibujo", "cs": "Pneumatiky — tlak a dezén", "hr": "Gume — tlak i profil"},
    "wiper_blades_replace":  {"en": "Wiper blades — replace",       "it": "Spazzole tergicristallo — sostituzione","fr": "Balais d'essuie-glace — remplacer",      "de": "Wischerblätter — wechseln", "pt-PT": "Escovas do limpa-para-brisas — substituição", "pl": "Pióra wycieraczek — wymiana", "nl": "Ruitenwisserbladen — vervangen", "es": "Escobillas del limpiaparabrisas — sustitución", "cs": "Stírací lišty — výměna", "hr": "Metlice brisača — zamjena"},
    "wiper_blades_inspect":  {"en": "Wiper blades — check",         "it": "Spazzole tergicristallo — controllo",  "fr": "Balais d'essuie-glace — vérifier",        "de": "Wischerblätter — prüfen", "pt-PT": "Escovas do limpa-para-brisas — verificação", "pl": "Pióra wycieraczek — kontrola", "nl": "Ruitenwisserbladen — controleren", "es": "Escobillas del limpiaparabrisas — comprobación", "cs": "Stírací lišty — kontrola", "hr": "Metlice brisača — provjera"},
    "driveshaft_boot_inspect":{"en":"Steering & drive-shaft boots — check","it":"Parapolvere sterzo/trasmissione — controllo","fr":"Soufflets direction & transmission — vérifier","de":"Manschetten Lenkung & Antrieb — prüfen", "pt-PT":"Foles da direção e da transmissão — verificação", "pl": "Osłony układu kierowniczego i napędu — kontrola", "nl": "Stuur- en aandrijfashoezen — controleren", "es": "Fuelles de dirección y transmisión — comprobación", "cs": "Manžety řízení a hnacích hřídelí — kontrola", "hr": "Manžete upravljača i poluosovina — provjera"},
    "battery_pack_inspect":  {"en": "HV battery pack — check",      "it": "Pacco batteria HV — controllo",        "fr": "Batterie HT — vérifier",                  "de": "HV-Batterie — prüfen", "pt-PT": "Bateria de alta tensão — verificação", "pl": "Akumulator wysokiego napięcia — kontrola", "nl": "HV-batterijpakket — controleren", "es": "Batería de alta tensión — comprobación", "cs": "Vysokonapěťová baterie — kontrola", "hr": "Visokonaponska baterija — provjera"},
    "drive_motor_inspect":   {"en": "Drive motor & reducer — check","it": "Motore e riduttore — controllo",       "fr": "Moteur & réducteur — vérifier",           "de": "Antriebsmotor & Reduktor — prüfen", "pt-PT": "Motor de tração e redutor — verificação", "pl": "Silnik napędowy i przekładnia — kontrola", "nl": "Aandrijfmotor en reductiekast — controleren", "es": "Motor de tracción y reductor — comprobación", "cs": "Trakční motor a reduktor — kontrola", "hr": "Pogonski motor i reduktor — provjera"},
    "hvac_system_check":     {"en": "A/C system — check",           "it": "Impianto A/C — controllo",             "fr": "Système de clim — vérifier",              "de": "Klimaanlage — prüfen", "pt-PT": "Sistema de A/C — verificação", "pl": "Układ klimatyzacji — kontrola", "nl": "Aircosysteem — controleren", "es": "Sistema de climatización — comprobación", "cs": "Klimatizace — kontrola", "hr": "Klima uređaj — provjera"},
    "charging_port_inspect": {"en": "Charging port — check",        "it": "Presa di ricarica — controllo",        "fr": "Prise de charge — vérifier",              "de": "Ladeanschluss — prüfen", "pt-PT": "Porta de carregamento — verificação", "pl": "Gniazdo ładowania — kontrola", "nl": "Laadpoort — controleren", "es": "Toma de carga — comprobación", "cs": "Nabíjecí zásuvka — kontrola", "hr": "Priključak za punjenje — provjera"},
    "lights_horn_check":     {"en": "Lights, horn, wipers — check", "it": "Luci, clacson, tergi — controllo",     "fr": "Feux, klaxon, essuie-glaces — vérifier",  "de": "Licht, Hupe, Wischer — prüfen", "pt-PT": "Luzes, cláxon, limpa-para-brisas — verificação", "pl": "Światła, klakson, wycieraczki — kontrola", "nl": "Verlichting, claxon, ruitenwissers — controleren", "es": "Luces, claxon, limpiaparabrisas — comprobación", "cs": "Světla, houkačka, stěrače — kontrola", "hr": "Svjetla, sirena, brisači — provjera"},
    "software_update_check": {"en": "Control software — check",     "it": "Software centralina — controllo",      "fr": "Logiciel de commande — vérifier",         "de": "Steuergerät-Software — prüfen", "pt-PT": "Software de controlo — verificação", "pl": "Oprogramowanie sterujące — kontrola", "nl": "Regelsoftware — controleren", "es": "Software de control — comprobación", "cs": "Řídicí software — kontrola", "hr": "Upravljački softver — provjera"},
}
_CATS = {
    "brakes":     {"en": "Brakes",      "it": "Freni",        "fr": "Freins",          "de": "Bremsen",  "pt-PT": "Travões", "pl": "Hamulce", "nl": "Remmen", "es": "Frenos", "cs": "Brzdy", "hr": "Kočnice", "icon": "🛑"},
    "tires":      {"en": "Tires",       "it": "Pneumatici",   "fr": "Pneus",           "de": "Reifen",   "pt-PT": "Pneus", "pl": "Opony", "nl": "Banden", "es": "Neumáticos", "cs": "Pneumatiky", "hr": "Gume", "icon": "🛞"},
    "drivetrain": {"en": "Drivetrain",  "it": "Trasmissione", "fr": "Transmission",    "de": "Antrieb",  "pt-PT": "Transmissão", "pl": "Układ napędowy", "nl": "Aandrijflijn", "es": "Transmisión", "cs": "Pohon", "hr": "Pogon", "icon": "⚙️"},
    "climate":    {"en": "Climate",     "it": "Clima",        "fr": "Climatisation",   "de": "Klima",    "pt-PT": "Climatização", "pl": "Klimatyzacja", "nl": "Klimaat", "es": "Climatización", "cs": "Klimatizace", "hr": "Klima", "icon": "❄️"},
    "cooling":    {"en": "Cooling",     "it": "Raffreddamento","fr": "Refroidissement", "de": "Kühlung", "pt-PT": "Arrefecimento", "pl": "Chłodzenie", "nl": "Koeling", "es": "Refrigeración", "cs": "Chlazení", "hr": "Hlađenje", "icon": "💧"},
    "battery":    {"en": "Battery",     "it": "Batteria",     "fr": "Batterie",        "de": "Batterie", "pt-PT": "Bateria", "pl": "Akumulator", "nl": "Batterij", "es": "Batería", "cs": "Baterie", "hr": "Baterija", "icon": "🔋"},
    "electrical": {"en": "Electrical",  "it": "Elettrico",    "fr": "Électrique",      "de": "Elektrik", "pt-PT": "Elétrico", "pl": "Elektryka", "nl": "Elektrisch", "es": "Sistema eléctrico", "cs": "Elektroinstalace", "hr": "Elektrika", "icon": "💡"},
    "exterior":   {"en": "Exterior",    "it": "Esterno",      "fr": "Extérieur",       "de": "Außen",    "pt-PT": "Exterior", "pl": "Nadwozie", "nl": "Buitenzijde", "es": "Exterior", "cs": "Exteriér", "hr": "Vanjski dio", "icon": "🪟"},
}
_CHROME = {
    "title":        {"en": "Maintenance",            "it": "Manutenzione", "fr": "Entretien", "de": "Wartung", "pt-PT": "Manutenção", "pl": "Serwis", "nl": "Onderhoud", "es": "Mantenimiento", "cs": "Údržba", "hr": "Održavanje"},
    "subtitle":     {"en": "Factory service schedule from your car's official manual", "it": "Programma di manutenzione ufficiale dal manuale della tua auto", "fr": "Programme d'entretien officiel issu du manuel de votre voiture", "de": "Werks-Wartungsplan aus dem offiziellen Handbuch Ihres Autos", "pt-PT": "Plano de manutenção de fábrica com base no manual oficial do seu carro", "pl": "Fabryczny plan przeglądów z oficjalnej instrukcji Twojego samochodu", "nl": "Fabrieksonderhoudsschema uit het officiële handboek van je auto", "es": "Plan de mantenimiento de fábrica, tomado del manual oficial de tu coche", "cs": "Tovární servisní plán z oficiálního návodu k vašemu autu", "hr": "Tvornički plan održavanja iz službenog priručnika vašeg vozila"},
    "odometer":     {"en": "Odometer",               "it": "Contachilometri", "fr": "Compteur", "de": "Kilometerstand", "pt-PT": "Odómetro", "pl": "Przebieg", "nl": "Kilometerstand", "es": "Cuentakilómetros", "cs": "Stav tachometru", "hr": "Kilometraža"},
    "overdue":      {"en": "Overdue",                "it": "Scaduti", "fr": "En retard", "de": "Überfällig", "pt-PT": "Em atraso", "pl": "Po terminie", "nl": "Te laat", "es": "Vencidos", "cs": "Po termínu", "hr": "Prekoračeno"},
    "soon":         {"en": "Due soon",               "it": "In scadenza", "fr": "Bientôt dû", "de": "Bald fällig", "pt-PT": "Em breve", "pl": "Wkrótce", "nl": "Binnenkort", "es": "Próximos", "cs": "Brzy na řadě", "hr": "Uskoro"},
    "ok":           {"en": "Up to date",             "it": "In regola", "fr": "À jour", "de": "Aktuell", "pt-PT": "Em dia", "pl": "Aktualne", "nl": "Op orde", "es": "Al día", "cs": "V pořádku", "hr": "U redu"},
    "log_btn":      {"en": "Log",                    "it": "Registra", "fr": "Enregistrer", "de": "Eintragen", "pt-PT": "Registar", "pl": "Zapisz", "nl": "Vastleggen", "es": "Registrar", "cs": "Zapsat", "hr": "Zabilježi"},
    "log_done":     {"en": "Mark this service as done", "it": "Registra questo intervento", "fr": "Marquer cet entretien comme fait", "de": "Diesen Service als erledigt markieren", "pt-PT": "Marcar este serviço como concluído", "pl": "Oznacz ten przegląd jako wykonany", "nl": "Deze onderhoudsbeurt als gedaan markeren", "es": "Marcar esta operación como hecha", "cs": "Označit tento servis jako provedený", "hr": "Označi ovaj servis kao obavljen"},
    "date":         {"en": "Date",                   "it": "Data", "fr": "Date", "de": "Datum", "pt-PT": "Data", "pl": "Data", "nl": "Datum", "es": "Fecha", "cs": "Datum", "hr": "Datum"},
    "note":         {"en": "Note (optional)",        "it": "Nota (opzionale)", "fr": "Note (facultatif)", "de": "Notiz (optional)", "pt-PT": "Nota (opcional)", "pl": "Notatka (opcjonalnie)", "nl": "Notitie (optioneel)", "es": "Nota (opcional)", "cs": "Poznámka (nepovinné)", "hr": "Bilješka (neobavezno)"},
    "save":         {"en": "Save",                   "it": "Salva", "fr": "Enregistrer", "de": "Speichern", "pt-PT": "Guardar", "pl": "Zapisz", "nl": "Opslaan", "es": "Guardar", "cs": "Uložit", "hr": "Spremi"},
    "cancel":       {"en": "Cancel",                 "it": "Annulla", "fr": "Annuler", "de": "Abbrechen", "pt-PT": "Cancelar", "pl": "Anuluj", "nl": "Annuleren", "es": "Cancelar", "cs": "Zrušit", "hr": "Odustani"},
    "last":         {"en": "Last",                   "it": "Ultimo", "fr": "Dernier", "de": "Zuletzt", "pt-PT": "Último", "pl": "Ostatnio", "nl": "Laatst", "es": "Última", "cs": "Naposledy", "hr": "Zadnje"},
    "never":        {"en": "Never logged",           "it": "Mai registrato", "fr": "Jamais enregistré", "de": "Nie eingetragen", "pt-PT": "Nunca registado", "pl": "Nigdy nie zapisano", "nl": "Nooit vastgelegd", "es": "Nunca registrada", "cs": "Dosud nezapsáno", "hr": "Nikad zabilježeno"},
    "from_delivery":{"en": "since delivery",         "it": "dalla consegna", "fr": "depuis la livraison", "de": "seit Übergabe", "pt-PT": "desde a entrega", "pl": "od odbioru", "nl": "sinds aflevering", "es": "desde la entrega", "cs": "od převzetí", "hr": "od preuzimanja"},
    "interval":     {"en": "interval",               "it": "intervallo", "fr": "intervalle", "de": "Intervall", "pt-PT": "intervalo", "pl": "interwał", "nl": "interval", "es": "intervalo", "cs": "interval", "hr": "interval"},
    "no_pack_title":{"en": "Schedule not available for this model yet", "it": "Programma non ancora disponibile per questo modello", "fr": "Programme pas encore disponible pour ce modèle", "de": "Plan für dieses Modell noch nicht verfügbar", "pt-PT": "Plano ainda não disponível para este modelo", "pl": "Plan niedostępny jeszcze dla tego modelu", "nl": "Schema nog niet beschikbaar voor dit model", "es": "Todavía no hay plan disponible para este modelo", "cs": "Plán pro tento model zatím není k dispozici", "hr": "Plan još nije dostupan za ovaj model"},
    "no_pack_body": {"en": "Mate ships validated BEV schedules for T03, B05, B10 and C10.", "it": "Mate include programmi BEV validati per T03, B05, B10 e C10.", "fr": "Mate fournit des programmes BEV validés pour T03, B05, B10 et C10.", "de": "Mate liefert validierte BEV-Pläne für T03, B05, B10 und C10.", "pt-PT": "O Mate disponibiliza planos BEV validados para T03, B05, B10 e C10.", "pl": "Mate zawiera zweryfikowane plany BEV dla T03, B05, B10 i C10.", "nl": "Mate levert gecontroleerde BEV-schema's voor T03, B05, B10 en C10.", "es": "Mate incluye planes BEV validados para el T03, el B05, el B10 y el C10.", "cs": "Mate obsahuje ověřené plány BEV pro T03, B05, B10 a C10.", "hr": "Mate sadrži potvrđene BEV planove za T03, B05, B10 i C10."},
    "provisional":  {"en": "Provisional schedule — to confirm against this model's manual.", "it": "Programma provvisorio — da confermare sul manuale di questo modello.", "fr": "Programme provisoire — à confirmer avec le manuel de ce modèle.", "de": "Vorläufiger Plan — anhand des Handbuchs dieses Modells zu bestätigen.", "pt-PT": "Plano provisório — a confirmar no manual deste modelo.", "pl": "Plan wstępny — do potwierdzenia w instrukcji tego modelu.", "nl": "Voorlopig schema — te bevestigen aan de hand van het handboek van dit model.", "es": "Plan provisional — por confirmar con el manual de este modelo.", "cs": "Předběžný plán — je třeba ho ověřit v návodu k tomuto modelu.", "hr": "Privremeni plan — potrebno potvrditi prema priručniku ovog modela."},
    "baseline_q":   {"en": "When did you take delivery of the car?", "it": "Quando hai ritirato l'auto?", "fr": "Quand avez-vous pris livraison de la voiture ?", "de": "Wann haben Sie das Auto übernommen?", "pt-PT": "Quando recebeu o carro?", "pl": "Kiedy samochód został odebrany?", "nl": "Wanneer heb je de auto opgehaald?", "es": "¿Cuándo recogiste el coche?", "cs": "Kdy jste auto převzali?", "hr": "Kada ste preuzeli vozilo?"},
    "baseline_hint":{"en": "Set the registration/delivery date so first-service due dates are accurate.", "it": "Imposta la data di immatricolazione/consegna per scadenze del primo tagliando accurate.", "fr": "Indiquez la date d'immatriculation/livraison pour des échéances de premier entretien exactes.", "de": "Geben Sie das Zulassungs-/Übergabedatum an, damit die ersten Service-Termine stimmen.", "pt-PT": "Defina a data de matrícula/entrega para que as datas da primeira revisão sejam precisas.", "pl": "Ustaw datę rejestracji/odbioru, aby terminy pierwszego przeglądu były dokładne.", "nl": "Stel de datum van registratie/aflevering in, zodat de termijnen van de eerste beurt kloppen.", "es": "Indica la fecha de matriculación o de entrega para que los plazos de la primera revisión sean exactos.", "cs": "Nastavte datum registrace/převzetí, aby termíny prvního servisu byly přesné.", "hr": "Postavite datum registracije/preuzimanja kako bi rokovi prvog servisa bili točni."},
    "baseline_save":{"en": "Set delivery date", "it": "Imposta data consegna", "fr": "Définir la date de livraison", "de": "Übergabedatum festlegen", "pt-PT": "Definir data de entrega", "pl": "Ustaw datę odbioru", "nl": "Afleverdatum instellen", "es": "Fijar la fecha de entrega", "cs": "Nastavit datum převzetí", "hr": "Postavi datum preuzimanja"},
    "baseline_set": {"en": "Delivery", "it": "Consegna", "fr": "Livraison", "de": "Übergabe", "pt-PT": "Entrega", "pl": "Odbiór", "nl": "Aflevering", "es": "Entrega", "cs": "Převzetí", "hr": "Preuzimanje"},
    "baseline_edit":{"en": "edit", "it": "modifica", "fr": "modifier", "de": "ändern", "pt-PT": "editar", "pl": "zmień", "nl": "wijzigen", "es": "cambiar", "cs": "upravit", "hr": "uredi"},
    "baseline_km":  {"en": "Odometer at delivery (km)", "it": "Odometro alla consegna (km)", "fr": "Compteur à la livraison (km)", "de": "Kilometerstand bei Übergabe (km)", "pt-PT": "Odómetro na entrega (km)", "pl": "Przebieg przy odbiorze (km)", "nl": "Kilometerstand bij aflevering (km)", "es": "Cuentakilómetros en la entrega (km)", "cs": "Stav tachometru při převzetí (km)", "hr": "Kilometraža pri preuzimanju (km)"},
    "baseline_km_hint": {"en": "0 if the car was new — so first-service bars start from the real odometer.", "it": "0 se l'auto era nuova — così le barre del primo tagliando partono dall'odometro reale.", "fr": "0 si la voiture était neuve — pour que les barres du premier entretien partent du vrai compteur.", "de": "0, wenn das Auto neu war — damit die Balken des ersten Service vom echten Kilometerstand ausgehen.", "pt-PT": "0 se o carro era novo — para que as barras da primeira revisão partam do odómetro real.", "pl": "0, jeśli samochód był nowy — aby paski pierwszego przeglądu startowały od rzeczywistego przebiegu.", "nl": "0 als de auto nieuw was — zodat de balken van de eerste beurt vanaf de echte kilometerstand beginnen.", "es": "0 si el coche era nuevo — así las barras de la primera revisión parten del cuentakilómetros real.", "cs": "0, pokud bylo auto nové — pruhy prvního servisu pak vycházejí ze skutečného stavu tachometru.", "hr": "0 ako je vozilo bilo novo — kako bi trake prvog servisa kretale od stvarne kilometraže."},
    "all_good":     {"en": "Everything is up to date.", "it": "È tutto in regola.", "fr": "Tout est à jour.", "de": "Alles ist aktuell.", "pt-PT": "Está tudo em dia.", "pl": "Wszystko jest aktualne.", "nl": "Alles is op orde.", "es": "Está todo al día.", "cs": "Vše je v pořádku.", "hr": "Sve je ažurno."},
    "next_first":   {"en": "First service", "it": "Primo tagliando", "fr": "Premier entretien", "de": "Erster Service", "pt-PT": "Primeira revisão", "pl": "Pierwszy przegląd", "nl": "Eerste onderhoudsbeurt", "es": "Primera revisión", "cs": "První servis", "hr": "Prvi servis"},
    "st_overdue":   {"en": "Overdue",   "it": "Scaduto", "fr": "En retard", "de": "Überfällig", "pt-PT": "Em atraso", "pl": "Po terminie", "nl": "Te laat", "es": "Vencida", "cs": "Po termínu", "hr": "Prekoračeno"},
    "st_soon":      {"en": "Due soon",  "it": "In scadenza", "fr": "Bientôt", "de": "Bald", "pt-PT": "Em breve", "pl": "Wkrótce", "nl": "Binnenkort", "es": "Próxima", "cs": "Brzy", "hr": "Uskoro"},
    "st_ok":        {"en": "OK",        "it": "In regola", "fr": "OK", "de": "OK", "pt-PT": "OK", "pl": "OK", "nl": "OK", "es": "OK", "cs": "OK", "hr": "OK"},
    "bar_time":     {"en": "time",      "it": "tempo", "fr": "temps", "de": "Zeit", "pt-PT": "tempo", "pl": "czas", "nl": "tijd", "es": "tiempo", "cs": "čas", "hr": "vrijeme"},
}


def _loc(d: dict, lang: str) -> str:
    return d.get(lang) or d.get("en") or ""


def chrome(lang: str) -> dict:
    return {k: _loc(v, lang) for k, v in _CHROME.items()}


# ── Pack loading (exact car_type match, no fallback) ──────────────────────────
_pack_cache: dict = {}


def load_pack(car_type: Optional[str]) -> Optional[dict]:
    if not car_type:
        return None
    key = car_type.strip().upper()
    if key in _pack_cache:
        return _pack_cache[key]
    found = None
    for f in sorted(PACKS_DIR.glob("*.json")):
        try:
            d = json.loads(f.read_text())
        except Exception:
            continue
        if key in [str(m).upper() for m in d.get("model_compat", [])]:
            found = d
            break
    _pack_cache[key] = found
    return found


# ── Logs + baseline ───────────────────────────────────────────────────────────
def _ensure_table(conn) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS maintenance_logs (
        id INTEGER PRIMARY KEY, vehicle_id INTEGER, service_type TEXT NOT NULL,
        done_date TEXT NOT NULL, done_odometer_km REAL, note TEXT, cost REAL,
        created_at TEXT DEFAULT (datetime('now')))""")
    if "cost" not in {r[1] for r in conn.execute("PRAGMA table_info(maintenance_logs)")}:
        try:
            conn.execute("ALTER TABLE maintenance_logs ADD COLUMN cost REAL")
        except sqlite3.OperationalError as exc:      # the poller added it in between
            if "duplicate column name" not in str(exc).lower():
                raise


def latest_logs(vehicle_id: int) -> dict:
    """Most-recent log per service_type → {service_type: {done_date, done_odometer_km, note}}."""
    try:
        rows = db_reader._get().execute(
            "SELECT service_type, done_date, done_odometer_km, note, cost FROM maintenance_logs "
            "WHERE vehicle_id=? ORDER BY done_date DESC, id DESC", (vehicle_id,)).fetchall()
    except sqlite3.OperationalError:
        return {}
    out: dict = {}
    for r in rows:
        out.setdefault(r["service_type"], dict(r))   # first seen = most recent (sorted desc)
    return out


def add_log(vehicle_id: int, service_type: str, done_date: str,
            done_km: Optional[float], note: str = "", cost: Optional[float] = None) -> None:
    conn = db_reader._conn_rw()
    _ensure_table(conn)
    conn.execute(
        "INSERT INTO maintenance_logs (vehicle_id, service_type, done_date, done_odometer_km, note, cost) "
        "VALUES (?,?,?,?,?,?)", (vehicle_id, service_type, done_date, done_km, note or None, cost))
    conn.commit()


def delete_log(vehicle_id: int, service_type: str) -> None:
    """Remove the most recent log for a service_type (an 'undo' for a mis-entry)."""
    conn = db_reader._conn_rw()
    _ensure_table(conn)
    row = conn.execute("SELECT id FROM maintenance_logs WHERE vehicle_id=? AND service_type=? "
                       "ORDER BY done_date DESC, id DESC LIMIT 1", (vehicle_id, service_type)).fetchone()
    if row:
        conn.execute("DELETE FROM maintenance_logs WHERE id=?", (row["id"],))
        conn.commit()


def get_baseline():
    """The car's start-of-service anchor (date, km, explicit?). If the user hasn't set
    one, infer it from the earliest odometer/date Mate has seen (so a new car still gets
    sensible first-service dates) and flag explicit=False so the UI can prompt."""
    d = _setting("maint_baseline_date")
    k = _setting("maint_baseline_km")
    if d:
        try:
            return d, (float(k) if k != "" else 0.0), True
        except ValueError:
            pass
    # 🔴 Scoped to the SELECTED car. Unscoped, this took the earliest date and the lowest odometer
    # of every car on the account: a C10 delivered in 2026 at 7 777 km inherited a T03's 2021 and
    # its 11 111, and every service interval on the page was then counted from the wrong car.
    # Found by sweeping 56 screens with two cars, not by a report — it is the only one that leaked.
    row = db_reader._get().execute(
        "SELECT MIN(recorded_at) AS rd, MIN(odometer_km) AS ko FROM positions "
        "WHERE vehicle_id = COALESCE(?, vehicle_id) "
        "AND odometer_km IS NOT NULL AND odometer_km > 0",
        (db_reader._current_vehicle_id(),)).fetchone()
    bdate, bkm = None, 0.0
    if row and row["rd"]:
        dt = db_reader._local_dt(row["rd"])
        bdate = dt.date().isoformat() if dt else None
        bkm = float(row["ko"] or 0.0)
    return bdate, bkm, False


def _key(name: str) -> str:
    """`name` for the car in the picker — `name_<vin>` when there is a VIN to hang it on.

    The start of service is a fact about ONE car (its delivery date and the kilometres on it that
    day), and it was stored install-wide: setting it on one car set it on the other. The bare key
    stays readable as the fallback, so an install that wrote one before this existed keeps it.
    Same shape as the per-car capacity and the per-car PIN."""
    vin = (db_reader._selected_vin() or "").strip().lower()
    return f"{name}_{vin}" if vin else name


def _setting(name: str) -> str:
    """The car's own value, or the install-wide one it used to share."""
    return db_reader.get_setting(_key(name), "") or db_reader.get_setting(name, "")


def set_baseline(date_iso: str, km: Optional[float]) -> None:
    db_reader.set_setting(_key("maint_baseline_date"), date_iso)
    if km is not None:
        db_reader.set_setting(_key("maint_baseline_km"), str(km))


# ── The log book and the tyre sets (D#493) ────────────────────────────────────
# A dated record of what happens to the car, beside the services of the programme: tyre changes,
# modifications, breakdowns, damage. Rows of maintenance_logs whose service_type is "event_<kind>",
# which no pack item uses, so compute() never reads them as a service. The tyre sets are counted
# from the tyre entries: each set from the day its entry says it went on.
EVENT_KINDS = ("tyres_winter", "tyres_summer", "modification", "breakdown", "damage", "other")
EVENT_ICONS = {"tyres_winter": "🛞", "tyres_summer": "🛞", "modification": "🔧",
               "breakdown": "⚠️", "damage": "💥", "other": "📝"}
TYRE_POSITIONS = ("front_left", "front_right", "rear_left", "rear_right")
_TYRE_CORNERS = dict(zip(TYRE_POSITIONS, ("fl", "fr", "rl", "rr")))
_TYRE_NUMBER = r"([0-9]+(?:[.,][0-9]+)?(?:e[+-]?[0-9]+)?)"
_EVENT = "event_"
_TYRES = {"tyres_winter": "winter", "tyres_summer": "summer"}


def _iso_day(s: str) -> Optional[date]:
    try:
        return date.fromisoformat(str(s).strip()) if len(str(s).strip()) == 10 else None
    except ValueError:
        return None


def _daily_odometer(vehicle_id: int) -> dict:
    """{local day: highest odometer read that day} of one car, from the positions it recorded."""
    rows = db_reader._get().execute(
        "SELECT substr(recorded_at, 1, 13) AS h, MAX(recorded_at) AS t, MAX(odometer_km) AS o "
        "FROM positions WHERE vehicle_id = ? AND odometer_km IS NOT NULL AND odometer_km > 0 "
        "GROUP BY h ORDER BY h", (vehicle_id,)).fetchall()
    tz = db_reader._local_tz()
    daily: dict = {}
    for r in rows:
        dt = db_reader._local_dt(r["t"], tz)
        if dt is None:
            continue
        d = dt.date()
        daily[d] = max(daily.get(d, 0.0), float(r["o"]))
    return daily


def _odometer_on(daily: dict, day: date) -> Optional[float]:
    """The last reading of that local day, else of the last day before it with one; None if none."""
    known = [d for d in daily if d <= day]
    return daily[max(known)] if known else None


def add_event(vehicle_id: int, kind: str, day: str, km: Optional[float], note: str,
              cost: Optional[float]) -> Optional[str]:
    """Write one log-book entry. Returns None, or why nothing was written. A blank odometer is the
    one Mate read that day; a cost is never negative and stays NULL when not given."""
    d = _iso_day(day)
    if kind not in EVENT_KINDS:
        return "registry_bad_kind"
    if d is None:
        return "registry_bad_date"
    if cost is not None and cost < 0:
        return "registry_bad_cost"
    if km is None:
        km = _odometer_on(_daily_odometer(vehicle_id), d)
    add_log(vehicle_id, _EVENT + kind, d.isoformat(), km, note, cost)
    return None


def events(vehicle_id: int) -> list:
    """The car's log-book entries, newest first: {id, kind, date, km, note, cost}."""
    try:
        rows = db_reader._get().execute(
            "SELECT id, service_type, done_date, done_odometer_km, note, cost FROM maintenance_logs "
            "WHERE vehicle_id = ? AND service_type LIKE 'event\\_%' ESCAPE '\\' "
            "ORDER BY done_date DESC, id DESC", (vehicle_id,)).fetchall()
    except sqlite3.OperationalError:
        return []
    return [{"id": r["id"], "kind": r["service_type"][len(_EVENT):], "date": r["done_date"],
             "km": r["done_odometer_km"], "note": r["note"] or "", "cost": r["cost"]} for r in rows
            if r["service_type"][len(_EVENT):] in EVENT_KINDS]


def delete_event(vehicle_id: int, event_id: int) -> None:
    """Remove one entry of this car's log book; an id of another car or of a service does nothing."""
    conn = db_reader._conn_rw()
    _ensure_table(conn)
    conn.execute("DELETE FROM maintenance_logs WHERE id = ? AND vehicle_id = ? AND service_type LIKE 'event\\_%' "
                 "ESCAPE '\\'", (event_id, vehicle_id))
    conn.commit()


def get_tyre_prior_km() -> tuple:
    """(winter, summer) kilometres each set did before Mate's first reading, of the selected car."""
    def km(name):
        try:
            return float(_setting(name)) if _setting(name) != "" else 0.0
        except ValueError:
            return 0.0
    w, s = km("tyre_prior_km_winter"), km("tyre_prior_km_summer")
    return (int(w) if w == int(w) else w, int(s) if s == int(s) else s)


def set_tyre_prior_km(winter: Optional[float], summer: Optional[float]) -> Optional[str]:
    """Save both; None, or why nothing was saved (a negative number)."""
    if any(v is not None and v < 0 for v in (winter, summer)):
        return "registry_bad_km"
    db_reader.set_setting(_key("tyre_prior_km_winter"), str(winter or 0))
    db_reader.set_setting(_key("tyre_prior_km_summer"), str(summer or 0))
    return None


# ── The two fixed days of 5.0.0 → entries, once ───────────────────────────────
def _month_day(s: str) -> Optional[tuple]:
    """'MM-DD' → (month, day) when that day exists in EVERY year (no 29 February), else None."""
    try:
        m, d = (int(x) for x in str(s).split("-"))
        date(2001, m, d)          # 2001 is not a leap year
        return m, d
    except (ValueError, TypeError):
        return None


def _season_on(day: date, w: tuple, s: tuple) -> tuple:
    """Under the fixed days: the set on the car on `day` and the day it went on."""
    def last(md):
        d = date(day.year, *md)
        return d if d <= day else date(day.year - 1, *md)
    lw, ls = last(w), last(s)
    return ("winter", lw) if lw >= ls else ("summer", ls)


def convert_tyre_days(vehicle_id: int, today: date) -> None:
    """5.0.0 counted the sets from two days repeated every year, kept per car. Where they were
    switched on, write one tyre entry per change they stood for — from the change that put on the
    set of the first odometer day (or of today, without one) up to today — and switch them off, so
    this runs once and the totals stay the ones 5.0.0 showed. The days themselves are kept."""
    row = db_reader._get().execute("SELECT vin FROM vehicles WHERE id = ?", (vehicle_id,)).fetchone()
    vin = ((row and row["vin"]) or "").strip().lower()
    if not vin:
        return
    key = f"tyre_seasons_enabled_{vin}"
    if db_reader.get_setting(key, "") != "1":
        return
    w = _month_day(db_reader.get_setting(f"tyre_winter_on_{vin}", ""))
    s = _month_day(db_reader.get_setting(f"tyre_summer_on_{vin}", ""))
    already = any(e["kind"] in _TYRES for e in events(vehicle_id))   # the book wins: never a second set
    if w is not None and s is not None and w != s and not already:
        daily = _daily_odometer(vehicle_id)
        first = min(daily) if daily else today
        kind, d = _season_on(min(first, today), w, s)
        changes = [(kind, d)]
        while True:
            later = [date(y, *md) for y in (d.year, d.year + 1) for md in (w, s) if date(y, *md) > d]
            nxt = min(later)
            if nxt > today:
                break
            d = nxt
            changes.append(("winter" if (d.month, d.day) == w else "summer", d))
        for kind, d in changes:
            add_log(vehicle_id, _EVENT + "tyres_" + kind, d.isoformat(), _odometer_on(daily, d), "", None)
    db_reader.set_setting(key, "0")


def tyre_seasons(vehicle_id: Optional[int], today: date) -> Optional[dict]:
    """The tyre card of the Maintenance page, or None when the log book has no tyre entry.

    The set on the car on a day is the one of the latest tyre entry not after it; before the first
    entry no set is known and nothing is counted. The distance from one local day with a reading to
    the next goes to the set on the later day — a gap is not estimated. An odometer that goes back
    adds nothing. The kilometres before Mate are added to each set's total. No reading and nothing
    before Mate → None kilometres, not 0."""
    if vehicle_id is None:
        return None
    changes = sorted(((date.fromisoformat(e["date"]), e["id"], _TYRES[e["kind"]])
                      for e in events(vehicle_id) if e["kind"] in _TYRES))
    if not changes:
        return None

    def set_on(d):
        on = [c for c in changes if c[0] <= d]
        return on[-1][2] if on else None

    current = [c for c in changes if c[0] <= today]
    current = current[-1] if current else changes[0]
    since = current[0]
    prior_w, prior_s = get_tyre_prior_km()
    out = {"current": current[2], "since": since.isoformat(), "data_from": None,
           "season_km": None, "winter_km": (prior_w or None), "summer_km": (prior_s or None),
           "prior_winter_km": prior_w, "prior_summer_km": prior_s}
    daily = _daily_odometer(vehicle_id)
    if not daily:
        return out
    km = {"winter": 0.0, "summer": 0.0}
    season_km = 0.0
    top = None
    for d in sorted(daily):
        o = daily[d]
        if top is not None and o > top:
            which = set_on(d)
            if which is not None:
                km[which] += o - top
            if since <= d <= today:
                season_km += o - top
        top = o if top is None else max(top, o)
    out.update(data_from=min(daily).isoformat(), season_km=round(season_km),
               winter_km=round(km["winter"] + prior_w), summer_km=round(km["summer"] + prior_s))
    return out


def tyre_view(vehicle_id: Optional[int], lang: str) -> Optional[dict]:
    """tyre_seasons() of today, with the dates and distances as the page shows them."""
    import i18n
    s = tyre_seasons(vehicle_id, datetime.now().date())
    if s is None:
        return None
    system = units.get_unit_system()

    def day(iso):
        return i18n.fmt_day_month_year(lang, date.fromisoformat(iso)) if iso else None

    def dist(km):
        return _dist(km, lang, system) if km is not None else None
    return {**s, "since_disp": day(s["since"]), "data_from_disp": day(s["data_from"]),
            "season_disp": dist(s["season_km"]), "winter_disp": dist(s["winter_km"]),
            "summer_disp": dist(s["summer_km"]),
            "prior_winter_input": round(units.dist_val(s["prior_winter_km"], 0, system)),
            "prior_summer_input": round(units.dist_val(s["prior_summer_km"], 0, system))}


def events_view(vehicle_id: Optional[int], lang: str) -> list:
    """events() with the date and the distance as the page shows them."""
    import i18n
    if vehicle_id is None:
        return []
    system = units.get_unit_system()
    return [{**e, "date_disp": i18n.fmt_day_month_year(lang, date.fromisoformat(e["date"])),
             "km_disp": _dist(e["km"], lang, system) if e["km"] is not None else None}
            for e in events(vehicle_id)]


def history_view(vehicle: Optional[dict], lang: str, month: Optional[date] = None,
                 services=(), selected_day: Optional[date] = None) -> dict:
    """One month of saved services and log-book entries for the selected car."""
    import i18n

    vehicle_id = (vehicle or {}).get("id")
    month = selected_day or month
    month = month.replace(day=1) if month else None
    rows = []
    if vehicle_id is not None:
        try:
            conn = db_reader._get()
            if month is None:
                latest = conn.execute(
                    "SELECT MAX(done_date) FROM maintenance_logs WHERE vehicle_id = ?",
                    (vehicle_id,),
                ).fetchone()[0]
                month = (_parse_date(latest) or date.today()).replace(day=1)
            last_day = month.replace(day=calendar.monthrange(month.year, month.month)[1])
            rows = conn.execute(
                "SELECT id, service_type, done_date, done_odometer_km, note, cost "
                "FROM maintenance_logs WHERE vehicle_id = ? AND done_date BETWEEN ? AND ? "
                "ORDER BY done_date DESC, id DESC",
                (vehicle_id, month.isoformat(), last_day.isoformat()),
            ).fetchall()
        except sqlite3.OperationalError:
            pass
    month = month or date.today().replace(day=1)

    pack = load_pack((vehicle or {}).get("car_type")) or {"items": []}
    items = {item["service_type"]: item for item in pack["items"]}
    translate = i18n.get_t(lang)
    system = units.get_unit_system()
    grouped = {}
    for row in rows:
        day = _parse_date(row["done_date"])
        if day is None:
            continue
        service_type = row["service_type"]
        kind = service_type.removeprefix(_EVENT)
        if service_type.startswith(_EVENT) and kind in EVENT_KINDS:
            label = translate("event_" + kind)
            icon = EVENT_ICONS[kind]
        else:
            item = items.get(service_type, {})
            fallback = item.get("label", service_type.replace("_", " ").capitalize())
            label = _loc(_LABELS.get(service_type, {"en": fallback}), lang)
            icon = _CATS.get(item.get("category"), {}).get("icon", "🔧")
        km = row["done_odometer_km"]
        grouped.setdefault(day, []).append({
            "id": row["id"],
            "label": label,
            "icon": icon,
            "km_disp": _dist(km, lang, system) if km is not None else None,
            "note": row["note"],
            "cost": row["cost"],
        })

    due_by_date = {}
    for service in services:
        if service["due_date"]:
            due_by_date.setdefault(service["due_date"], []).append(service)
    today = date.today()
    days = [None] * month.weekday()
    for number in range(1, calendar.monthrange(month.year, month.month)[1] + 1):
        day = month.replace(day=number)
        entries = grouped.get(day, [])
        due = due_by_date.get(day, [])
        days.append({
            "id": day.isoformat(),
            "number": number,
            "label": i18n.fmt_day_month_year(lang, day),
            "entries": entries,
            "icons": dict.fromkeys(entry["icon"] for entry in entries),
            "due": due,
            "due_icons": dict.fromkeys(service["icon"] for service in due),
            "can_log": vehicle_id is not None,
            "future": day > today,
            "today": day == today,
            "selected": day == selected_day,
            "completion_date": min(day, today).isoformat(),
        })
    return {
        "label": i18n.fmt_month_year(lang, month),
        "value": month.isoformat()[:7],
        "today": today.isoformat(),
        "selected": selected_day.isoformat() if selected_day else "",
        "days": days,
        "has_entries": bool(grouped),
        "previous": _add_months(month, -1).isoformat() if month > date.min else None,
        "next": _add_months(month, 1).isoformat() if month < date.max.replace(day=1) else None,
    }


def delete_calendar_entry(vehicle_id: int, entry_id: int, day: date) -> None:
    """Remove one saved entry on the selected car and date."""
    conn = db_reader._conn_rw()
    _ensure_table(conn)
    conn.execute(
        "DELETE FROM maintenance_logs WHERE id = ? AND vehicle_id = ? AND done_date = ?",
        (entry_id, vehicle_id, day.isoformat()),
    )
    conn.commit()


def tyre_overview(vehicle_id: int, lang: str) -> dict:
    """Tread from the last saved check, and the most recent available pressure per displayed tyre."""
    import i18n

    t = i18n.get_t(lang)
    english = i18n.get_t("en")
    saved = latest_logs(vehicle_id).get("tire_inspect", {})
    note = saved.get("note") or ""
    check = _parse_date(saved.get("done_date"))
    frame = db_reader.latest_tyre_pressure_frame(vehicle_id) or {}
    recorded = db_reader._local_dt(frame.get("recorded_at"))
    # Older checks may have recorded a shared lower bound in a free-text note.
    shared = re.search(r"\ball (?:tyres?|tires?)\s+(?:were\s+|are\s+)?(?:above|over|>)\s*"
                       + _TYRE_NUMBER + r"\s*mm\b", note, re.IGNORECASE)
    lower_bound = float(shared[1].replace(",", ".")) if shared else None
    axle_pressure = re.search(r"\b(?:re[ -]?)?inflated to\s+" + _TYRE_NUMBER
                              + r"\s*(?:psi\s+)?front\s*[,;/]?\s*" + _TYRE_NUMBER
                              + r"\s*(?:psi\s+)?rear\b", note, re.IGNORECASE)
    # A post-inflation note with no unit can only be attributed where UK/US units are configured.
    legacy_psi = axle_pressure and ("psi" in axle_pressure[0].lower() or units.pressure_unit() == "psi")
    tyres = []
    for position, corner in _TYRE_CORNERS.items():
        label_key = "maintenance_tyre_" + position
        labels = "|".join(re.escape(label) for label in (english(label_key), t(label_key)))
        lines = re.findall(rf"^(?:{labels}):\s*([^\r\n]+)", note, re.IGNORECASE | re.MULTILINE)
        line = lines[-1] if lines else ""
        depths = re.findall(_TYRE_NUMBER + r"\s*mm\b", line, re.IGNORECASE)
        depth = min(float(value.replace(",", ".")) for value in depths) if depths else None
        bound = depth is None and lower_bound is not None
        if bound:
            depth = lower_bound

        colour = "unknown"
        if depth is not None:
            if depth > 4 or (bound and depth == 4):
                colour = "green"
            elif not bound:
                colour = "red" if depth <= 2 else "amber"

        bar = frame.get(f"tire_{corner}_bar")
        psi = units.bar_to_psi(bar) if bar is not None and bar > 0 else None
        manual = False
        if psi is None:
            pressure = re.search(_TYRE_NUMBER + r"\s*(psi|bar)\b", line, re.IGNORECASE)
            if pressure:
                psi = float(pressure[1].replace(",", "."))
                if pressure[2].lower() == "bar":
                    psi = units.bar_to_psi(psi)
                manual = True
            elif legacy_psi:
                psi = float(axle_pressure[1 if position.startswith("front_") else 2].replace(",", "."))
                manual = True
        tyres.append({
            "label": t(label_key),
            "depth": ((">" if bound else "") + f"{depth:g}") if depth is not None else None,
            "colour": colour,
            "pressure": f"{psi:.1f}".removesuffix(".0") if psi is not None else None,
            "low_pressure": psi is not None and psi < 31,
            "manual_pressure": manual,
        })
    return {
        "tyres": tyres,
        "check_date": i18n.fmt_day_month_year(lang, check) if check else "",
        "pressure_time": (i18n.fmt_day_month_year(lang, recorded) + recorded.strftime(" %H:%M")) if recorded else "",
    }


def add_calendar_log(vehicle: dict, form, lang: str) -> Optional[str]:
    """Save calendar input using the same rows and odometer fallback as the log book."""
    import i18n

    day = _iso_day(form.get("date"))
    if day is None or day > date.today():
        return "registry_bad_date"
    service = form.get("service_type", "")
    pack = load_pack(vehicle.get("car_type")) or {"items": []}
    kind = service[len(_EVENT):] if service.startswith(_EVENT) else ""
    if kind not in EVENT_KINDS and not any(item["service_type"] == service for item in pack["items"]):
        return "registry_bad_kind"

    def number(field):
        raw = str(form.get(field, "")).strip().replace(",", ".")
        if not raw:
            return None
        value = float(raw)
        if not math.isfinite(value) or value < 0:
            raise ValueError(field)
        return value

    try:
        km = number("km")
        cost = number("cost")
    except ValueError:
        return "maintenance_bad_numbers"
    note = form.get("note", "").strip()[:200]
    if service == "tire_inspect":
        t = i18n.get_t(lang)
        pressure_unit = units.pressure_unit()
        tread_fields = ("inner", "middle", "outer") if form.get("tread_mode") == "3" else ("single",)
        readings = []
        try:
            for position in TYRE_POSITIONS:
                values = []
                pressure = number(position + "_pressure")
                if pressure is not None:
                    values.append(f"{t('maintenance_pressure')} {pressure:g} {pressure_unit}")
                for field in tread_fields:
                    depth = number(position + "_" + field)
                    if depth is not None:
                        values.append(f"{t('maintenance_tread_' + field)} {depth:g} mm")
                if values:
                    readings.append(f"{t('maintenance_tyre_' + position)}: " + ", ".join(values))
        except ValueError:
            return "maintenance_bad_numbers"
        note = "\n".join(([note] if note else []) + readings)

    vehicle_id = vehicle["id"]
    km = units.dist_to_km(km) if km is not None else None
    if kind:
        return add_event(vehicle_id, kind, day.isoformat(), km, note, cost)
    if km is None:
        km = _odometer_on(_daily_odometer(vehicle_id), day)
    add_log(vehicle_id, service, day.isoformat(), km, note, cost)
    return None


# ── Formatting helpers (distance respects the user's unit system) ─────────────
def _grp(n, lang: str) -> str:
    s = f"{int(round(n)):,}"
    return s.replace(",", ".") if lang != "en" else s


def _dist(km, lang: str, system: str) -> str:
    """A km distance → '20.000 km' (metric) or '12.427 mi' (imperial), grouped by lang."""
    v = units.dist_val(km, 0, system)
    return f"{_grp(v, lang)} {units.dist_unit(system)}"


def _parse_date(s) -> Optional[date]:
    if not s:
        return None
    try:
        return date.fromisoformat(str(s)[:10])
    except ValueError:
        return None


def _add_months(d: date, months: int) -> date:
    m = d.month - 1 + months
    y = d.year + m // 12
    m = m % 12 + 1
    day = min(d.day, calendar.monthrange(y, m)[1])
    return date(y, m, day)


# Dynamic phrase fragments (10 languages: en/it/fr/de/pt-PT/pl/nl/es/cs/hr; a missing key falls back to en).
_P = {
    "en": {"first": "First service: in ", "in_": "In ", "overdue": "Overdue by ", "every": "every ", "or": " or ",
           "yN": "{n} years", "y1": "1 year", "moN": "{n} months", "mo1": "1 month", "dN": "{n} days", "d1": "1 day"},
    "it": {"first": "Primo tagliando: tra ", "in_": "Tra ", "overdue": "Scaduto da ", "every": "ogni ", "or": " o ",
           "yN": "{n} anni", "y1": "1 anno", "moN": "{n} mesi", "mo1": "1 mese", "dN": "{n} giorni", "d1": "1 giorno"},
    "fr": {"first": "Premier entretien : dans ", "in_": "Dans ", "overdue": "En retard de ", "every": "tous les ", "or": " ou ",
           "yN": "{n} ans", "y1": "1 an", "moN": "{n} mois", "mo1": "1 mois", "dN": "{n} jours", "d1": "1 jour"},
    "de": {"first": "Erster Service: in ", "in_": "In ", "overdue": "Überfällig seit ", "every": "alle ", "or": " oder ",
           "yN": "{n} Jahre", "y1": "1 Jahr", "moN": "{n} Monate", "mo1": "1 Monat", "dN": "{n} Tage", "d1": "1 Tag"},
    "pt-PT": {"first": "Primeira revisão: em ", "in_": "Em ", "overdue": "Em atraso há ", "every": "a cada ", "or": " ou ",
        "yN": "{n} anos", "y1": "1 ano", "moN": "{n} meses", "mo1": "1 mês", "dN": "{n} dias", "d1": "1 dia"},
    # Polish plurals inflect with the count (2 lata / 5 lat); a single form is the compromise this
    # substitution allows, so the genitive plural is used — it reads correctly for every n except 2-4.
    "pl": {"first": "Pierwszy przegląd: za ", "in_": "Za ", "overdue": "Po terminie od ", "every": "co ", "or": " lub ",
           "yN": "{n} lat", "y1": "1 rok", "moN": "{n} mies.", "mo1": "1 miesiąc", "dN": "{n} dni", "d1": "1 dzień"},
    "nl": {"first": "Eerste onderhoudsbeurt: over ", "in_": "Over ", "overdue": "Te laat sinds ", "every": "elke ", "or": " of ",
           "yN": "{n} jaar", "y1": "1 jaar", "moN": "{n} maanden", "mo1": "1 maand", "dN": "{n} dagen", "d1": "1 dag"},
    "es": {"first": "Primera revisión: dentro de ", "in_": "Dentro de ", "overdue": "Vencida desde hace ", "every": "cada ", "or": " o ",
           "yN": "{n} años", "y1": "1 año", "moN": "{n} meses", "mo1": "1 mes", "dN": "{n} días", "d1": "1 día"},
    # Czech inflects with the count too (2 roky / 5 let); every fragment is followed by an accusative
    # after "za"/"o", and abbreviated units read correctly for any n.
    "cs": {"first": "První servis: za ", "in_": "Za ", "overdue": "Po termínu o ", "every": "jednou za ", "or": " nebo ",
           "yN": "{n} r.", "y1": "1 rok", "moN": "{n} měs.", "mo1": "1 měsíc", "dN": "{n} dní", "d1": "1 den"},
    # Croatian inflects with the count too (2 godine / 5 godina); abbreviated units read correctly for any n.
    "hr": {"first": "Prvi servis: za ", "in_": "Za ", "overdue": "Prekoračeno za ", "every": "svakih ", "or": " ili ",
           "yN": "{n} god.", "y1": "1 god.", "moN": "{n} mj.", "mo1": "1 mj.", "dN": "{n} d.", "d1": "1 dan"},
}


def _p(lang: str) -> dict:
    return _P.get(lang, _P["en"])


def _dur(days: int, lang: str) -> str:
    """Human duration for a positive number of days, in the UI language."""
    days = int(round(days))
    p = _p(lang)
    if days >= 365:
        y = round(days / 365)
        return p["yN"].format(n=y) if y > 1 else p["y1"]
    if days >= 55:
        return p["moN"].format(n=round(days / _DAYS_PER_MONTH))
    if days >= 25:
        return p["mo1"]
    if days <= 1:
        return p["d1"]
    return p["dN"].format(n=days)


def _months_text(m: int, lang: str) -> str:
    p = _p(lang)
    if m % 12 == 0:
        y = m // 12
        return p["yN"].format(n=y) if y > 1 else p["y1"]
    return p["moN"].format(n=m)


def _interval_text(item: dict, lang: str, system: str) -> str:
    p = _p(lang)
    parts = []
    if item.get("interval_km"):
        parts.append(_dist(item["interval_km"], lang, system))
    if item.get("interval_months"):
        parts.append(_months_text(item["interval_months"], lang))
    body = p["or"].join(parts) if parts else ""
    return (p["every"] + body) if body else ""


def compute(vehicle: Optional[dict], current_km: Optional[float], lang: str) -> dict:
    """Build the per-item due/overdue view for the maintenance page."""
    car_type = (vehicle or {}).get("car_type")
    pack = load_pack(car_type)
    system = units.get_unit_system()
    if not pack:
        return {"has_pack": False, "car_type": car_type}

    vehicle_id = (vehicle or {}).get("id")
    logs = latest_logs(vehicle_id) if vehicle_id is not None else {}
    bdate_s, bkm, b_explicit = get_baseline()
    bdate = _parse_date(bdate_s)
    today = datetime.now().date()

    items, n_over, n_soon, n_ok = [], 0, 0, 0
    for it in pack["items"]:
        st = it["service_type"]
        log = logs.get(st)
        from_log = log is not None
        anchor_km = (log["done_odometer_km"] if from_log and log["done_odometer_km"] is not None else bkm)
        anchor_date = (_parse_date(log["done_date"]) if from_log else bdate)

        ikm = it.get("interval_km")
        imo = it.get("interval_months")
        mode = it.get("trigger_mode", "or")

        rem_km = km_pct = None
        if ikm and anchor_km is not None and current_km is not None:
            rem_km = (anchor_km + ikm) - current_km
            km_pct = max(0, min(120, round((current_km - anchor_km) / ikm * 100)))
        rem_days = time_pct = None
        due_date = None
        if imo and anchor_date is not None:
            due_date = _add_months(anchor_date, imo)
            rem_days = (due_date - today).days
            time_pct = max(0, min(120, round((today - anchor_date).days / (imo * _DAYS_PER_MONTH) * 100)))

        axes = []
        if mode in ("or", "and", "km") and rem_km is not None:
            axes.append(("km", rem_km, km_pct))
        if mode in ("or", "and", "time") and rem_days is not None:
            axes.append(("time", rem_days, time_pct))

        if not axes:
            status = "unknown"
        else:
            over = [a for a in axes if a[1] is not None and a[1] <= 0]
            is_over = (len(over) == len(axes)) if mode == "and" else (len(over) > 0)
            if is_over:
                status = "overdue"
            elif any((a[0] == "km" and a[1] <= SOON_KM) or (a[0] == "time" and a[1] <= SOON_DAYS) for a in axes):
                status = "soon"
            else:
                status = "ok"

        head = None
        if axes:
            head = min(over, key=lambda a: a[1]) if status == "overdue" \
                else max(axes, key=lambda a: (a[2] if a[2] is not None else 0))

        next_text = ""
        if head:
            axis, rem, _pct = head
            p = _p(lang)
            if status == "overdue":
                mag = _dist(-rem, lang, system) if axis == "km" else _dur(-rem, lang)
                next_text = p["overdue"] + mag
            else:
                mag = _dist(rem, lang, system) if axis == "km" else _dur(rem, lang)
                next_text = (p["first"] if not from_log else p["in_"]) + mag

        if from_log:
            km_part = f" · {_dist(log['done_odometer_km'], lang, system)}" if log["done_odometer_km"] is not None else ""
            last_text = f"{str(log['done_date'])[:10]}{km_part}"
        else:
            last_text = _loc(_CHROME["from_delivery"], lang)

        cat = _CATS.get(it.get("category", ""), {"en": it.get("category", ""), "it": it.get("category", ""), "icon": "🔧"})
        items.append({
            "service_type": st,
            "label": _loc(_LABELS.get(st, {"en": it.get("label", st)}), lang),
            "category": _loc(cat, lang),
            "icon": cat.get("icon", "🔧"),
            "due_date": due_date if mode in ("or", "and", "time") else None,
            "status": status,
            "priority": it.get("priority", "routine"),
            "next_text": next_text,
            "interval_text": _interval_text(it, lang, system),
            "last_text": last_text,
            "from_log": from_log,
            "last_cost": log.get("cost") if from_log else None,
            "km_pct": km_pct,
            "time_pct": time_pct,
        })
        n_over += status == "overdue"
        n_soon += status == "soon"
        n_ok += status in ("ok", "unknown")

    order = {"overdue": 0, "soon": 1, "ok": 2, "unknown": 3}
    items.sort(key=lambda x: (order.get(x["status"], 9), x["category"]))

    return {
        "has_pack": True,
        "verified": bool(pack.get("verified")),
        "car_type": car_type,
        "summary": {"overdue": n_over, "soon": n_soon, "ok": n_ok, "total": len(items)},
        "rows": items,   # NOT "items": Jinja's maint.items resolves to dict.items() (a method)
        "attention": [i for i in items if i["status"] in ("overdue", "soon")],
        "baseline_date": bdate_s,
        "baseline_explicit": b_explicit,
        "baseline_km_input": round(units.dist_val(bkm, 0, system)) if bkm is not None else 0,
        "current_km_disp": units.dist(current_km, 0) if current_km is not None else None,
        "current_km_input": units.dist_val(current_km, 0, system) if current_km is not None else None,
        "dist_unit": units.dist_unit(system),
    }
