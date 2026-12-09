# Entitäten per CSV in die PMB importieren

Diese Datei legt fest, wie CSV-Dateien aufgebaut sein müssen, damit sie automatisiert in die PMB importiert werden können. Für jeden der fünf Entitätstypen gibt es eine eigene Vorlage:

| Entitätstyp | Modell        | Dateiname (Empfehlung)    |
|-------------|---------------|---------------------------|
| Person      | `Person`      | `<domain>_persons.csv`      |
| Ort         | `Place`       | `<domain>_places.csv`       |
| Institution | `Institution` | `<domain>_institutions.csv` |
| Ereignis    | `Event`       | `<domain>_events.csv`       |
| Werk        | `Work`        | `<domain>_works.csv`        |

Eine CSV-Datei enthält immer nur Entitäten **eines** Typs.

Vorlagen zum Ausfüllen liegen in [import-templates/](import-templates/): [persons.csv](import-templates/persons.csv), [places.csv](import-templates/places.csv), [works.csv](import-templates/works.csv), [institutions.csv](import-templates/institutions.csv), [events.csv](import-templates/events.csv). Jede enthält alle Spalten des Typs und eine Beispielzeile, die vor dem Ausfüllen gelöscht wird.

### Bearbeiten in Google Sheets

Das Format ist so gewählt, dass Google Sheets beim Import keine Werte verändert. Die Vorlagen können einfach in Google Drive hochgeladen und als Google-Tabelle geöffnet werden; für die PMB wird über *Datei → Herunterladen → Kommagetrennte Werte (.csv)* exportiert. Getestet am 9.12.2026 (Upload mit Umwandlung in eine Google-Tabelle, deutsche Spracheinstellung, Export als CSV):

| unverändert                                                         | verändert (deshalb nicht verwendet)                  |
|---------------------------------------------------------------------|------------------------------------------------------|
| Daten wie `1862-05-15`, `1862-05`, `1894`, `15.5.1862`, `ab 1900`    | `88:50` → `88:50:00` (Uhrzeit), daher `r88:50`        |
| geschriebene Daten wie `[5.?] Mai 1900<1900-05-05>`                  | `-1109:12695` → `-1320:35:00`, daher `r-1109:12695`   |
| URIs, Listen mit `\|`, Beziehungen mit `r` wie `r88:50{1862-05-15}`  | `48.20849` → `4.820.849`, daher `geo:48.20849,16.37208` |
| `geo:48.20849,16.37208`                                              | |

Unabhängig vom Format gilt außerdem: Ein Wert darf nicht mit `=` beginnen, sonst berechnet Sheets ihn als Formel; und führende Nullen gehen verloren (`0050` → `50`). Beides kommt in den Vorlagen nicht vor.

## 1. Allgemeine Regeln

- **Kodierung:** UTF-8 ohne BOM. Texte werden beim Import in Unicode-NFC normalisiert.
- **Feldtrenner:** Komma (`,`).
- **Textbegrenzer:** doppeltes Anführungszeichen (`"`). Ein Anführungszeichen im Wert wird verdoppelt (`""`).
- **Kopfzeile:** Die erste Zeile enthält die Spaltennamen genau so, wie sie unten stehen. Alle Spaltennamen sind klein geschrieben und enthalten keine Leerzeichen; Wörter sind mit `_` verbunden. Bindestriche kommen nur vor, wo der Name eines Labeltyps sie enthält (z. B. `label_person_geburtsname-vorname`). Die Reihenfolge der Spalten ist beliebig. Optionale Spalten dürfen fehlen.
- **Mehrere Werte in einer Zelle:** werden mit `|` getrennt, z. B. `Schriftsteller/Schriftstellerin|Arzt/Ärztin`. Leerzeichen vor und nach `|` werden entfernt. Ein `|` darf deshalb in keinem Wert selbst vorkommen.
- **Leere Zelle:** Es gibt keinen Wert. Bei einer Aktualisierung (siehe `pmb_id`) bleibt der bestehende Wert dann unverändert.
- **Eine Zeile = eine Entität.**

## 2. Spalten für alle Entitätstypen

| Spalte               | Pflicht | Mehrfach (`\|`) | Inhalt |
|----------------------|---------|-----------------|--------|
| `domain`             | **ja**  | nein            | Domain des Projekts, für das der Eintrag importiert wird, z. B. `schnitzler-briefe`. Erlaubte Werte siehe Abschnitt 5. |
| `domain_uri`         | empfohlen | ja            | URL der Entität im Projekt, z. B. `https://schnitzler-briefe.acdh.oeaw.ac.at/pmb2121.html`. Wird als URI mit der Domain aus `domain` gespeichert. |
| `pmb_id`             | nein    | nein            | ID einer schon bestehenden PMB-Entität (nur die Zahl, z. B. `2121`). Ist sie gesetzt, wird diese Entität ergänzt statt eine neue angelegt. |
| `name`               | **ja**  | nein            | Hauptname bzw. -titel. Bei Personen der Nachname. |
| `uris`               | nein    | ja              | Normdaten-URIs (GND, Wikidata, GeoNames, ÖBL …). Die Domain jeder URI wird aus ihrer Adresse bestimmt. |
| `start_date_written` | nein    | nein            | Anfangsdatum (Person: Geburt; Ort/Institution: Gründung; Ereignis: Beginn; Werk: Entstehung bzw. Erscheinen). Formate siehe Abschnitt 6. |
| `end_date_written`   | nein    | nein            | Enddatum (Person: Tod; Institution: Auflösung; Ereignis: Ende). |
| `person`             | nein    | ja              | Beziehungen zu Personen (siehe „Beziehungen“). |
| `place`              | nein    | ja              | Beziehungen zu Orten. |
| `work`               | nein    | ja              | Beziehungen zu Werken. |
| `institution`        | nein    | ja              | Beziehungen zu Institutionen. |
| `event`              | nein    | ja              | Beziehungen zu Ereignissen. |
| `label_<labeltyp>`   | nein    | ja              | Weitere Namen. Für jeden Labeltyp eine eigene Spalte: `label_` und der Name des Labeltyps in Kleinbuchstaben, z. B. `label_person_pseudonym` für den Labeltyp `Person_Pseudonym`. Erlaubt sind nur die Labeltypen mit dem Präfix des Entitätstyps (siehe Vorlagen). |
| `collection`         | nein    | ja              | Namen weiterer Sammlungen, denen die Entität zugeordnet wird. Die Sammlung des Projekts ergibt sich bereits aus `domain`. |
| `notes`              | nein    | nein            | Anmerkungen. |
| `references`         | nein    | nein            | Literatur und Quellenangaben. |
| `img_url`            | nein    | nein            | URL eines Bildes, z. B. von Wikimedia Commons. |

### Zuordnung zu bestehenden Entitäten (Dubletten)

Bevor eine neue Entität angelegt wird, wird in dieser Reihenfolge gesucht:

1. `pmb_id`: Die Entität mit dieser ID wird verwendet.
2. `uris` und `domain_uri`: Ist eine der URIs schon in der PMB gespeichert, wird die zugehörige Entität verwendet.
3. Wird nichts gefunden, wird eine neue Entität angelegt. Ist eine GND-, Wikidata- oder GeoNames-URI angegeben, werden die Grunddaten von dort geholt und durch die Werte der CSV ergänzt.

Zeigen zwei URIs einer Zeile auf zwei verschiedene PMB-Entitäten, wird die Zeile nicht importiert, sondern im Fehlerbericht ausgegeben.

### Vokabulare

In den Spalten `profession`, `title` und `kind` muss der Wert genau einem Eintrag im jeweiligen PMB-Vokabular entsprechen, inklusive Groß- und Kleinschreibung und eventueller Kürzel in Klammern (z. B. `Besiedelter Ort (A.BSO)`). Statt des Namens kann auch die ID des Vokabulareintrags angegeben werden. Das ist bei mehrdeutigen Namen nötig, etwa bei Berufen, die mehrfach vorkommen. Unbekannte Werte werden **nicht** neu angelegt, sondern im Fehlerbericht ausgegeben.

## 3. Beziehungen

### Aufbau

Jede CSV hat fünf Beziehungsspalten, eine je Ziel-Entitätstyp: `person`, `place`, `work`, `institution`, `event`. Die Spalte gibt an, **wohin** die Beziehung führt; die Zeile ist die Entität, **von der** sie ausgeht. Eine Beziehung wird so geschrieben:

```text
r<beziehungs-id>:<ziel>
r<beziehungs-id>:<ziel>{<von>}
r<beziehungs-id>:<ziel>{<von>;<bis>}
```

Mehrere Beziehungen in einer Zelle werden mit `|` getrennt.

| Teil              | Inhalt |
|-------------------|--------|
| `r`               | fester Anfang jeder Beziehung (für „relation“). Ohne den Buchstaben würde Google Sheets z. B. `88:50` als Uhrzeit 88:50:00 lesen. |
| `<beziehungs-id>` | ID des Beziehungstyps in der PMB (siehe Spickzettel). Bei Beziehungen zwischen zwei Entitäten desselben Typs mit vorangestelltem `-` für die Gegenrichtung, also `r-1109:…` (siehe unten). |
| `:`               | trennt die ID vom Ziel. Maßgeblich ist der **erste** Doppelpunkt, das Ziel darf also eine URI mit `https:` sein. |
| `<ziel>`          | Verweis auf die andere Entität: PMB-ID oder URI (siehe „Ziel“). |
| `{…}`             | optional: Datum der Beziehung. Geschweifte Klammern kommen weder in URIs noch in Datumsangaben vor. |
| `<von>;<bis>`     | Anfangs- und Enddatum, getrennt durch `;`. Jedes der beiden darf leer sein. Es gelten alle Formate aus Abschnitt 6, auch geschriebene Daten wie `[5.?] Mai 1900<1900-05-05>`. Sie werden als `start_date_written` bzw. `end_date_written` der Beziehung gespeichert. |

Beispiele:

| Eintrag (in der Spalte `place` einer Personen-CSV) | Bedeutung |
|------------------------------------------|-----------|
| `r88:50`                                  | geboren in Wien (PMB-ID 50), ohne Datum |
| `r88:50{1862-05-15}`                      | dasselbe mit Datum |
| `r88:https://www.geonames.org/2761369`    | Ziel über eine URI statt der PMB-ID |
| `r88:50{[5.?] Mai 1900<1900-05-05>}`      | mit geschriebenem Datum: angezeigt wird der Text, gerechnet wird mit dem Datum in spitzen Klammern |
| `r1181:50{1870;1880}`                     | hält sich auf in Wien (1181), mit Anfangs- und Enddatum |
| `r1181:50{;1880}`                         | dasselbe, nur mit Enddatum |
| `r88:50{1862-05-15}\|r89:50{1931-10-21}`   | zwei Beziehungen in einer Zelle |

Enthält eine Zelle ein Komma (etwa in `um 1900<1900-01-01,1895-01-01,1905-12-31>`), muss sie wie jeder CSV-Wert mit Komma in `"` stehen.

### Ziel

In Beziehungsspalten steht keine Bezeichnung, denn Namen sind nicht eindeutig. Stattdessen steht dort ein Verweis in einer dieser Formen:

| Form                       | Beispiel |
|----------------------------|----------|
| PMB-ID                     | `50` |
| PMB-URI                    | `https://pmb.acdh.oeaw.ac.at/entity/50/` |
| Normdaten-URI              | `https://www.geonames.org/2761369`, `https://d-nb.info/gnd/118609807` |
| Projekt-URI (`domain_uri`) | `https://schnitzler-briefe.acdh.oeaw.ac.at/pmb50.html` |

Der Verweis wird so aufgelöst:

1. Ist es eine PMB-ID oder eine URI, die schon in der PMB gespeichert ist, wird die zugehörige Entität verwendet. Sie muss den Typ haben, den die Spalte angibt.
2. Ist es eine GND-, Wikidata- oder GeoNames-URI, die noch nicht in der PMB gespeichert ist, wird die Entität aus den Normdaten neu angelegt.
3. Sonst kann der Verweis nicht aufgelöst werden. Die Entität der Zeile wird trotzdem importiert, nur diese Beziehung fehlt, und der Verweis wird im Fehlerbericht ausgegeben.

### Richtung

- **Verschiedene Entitätstypen** (z. B. Person – Ort): Die Richtung ergibt sich aus den Typen. `r88` bedeutet „Person geboren in Ort“, egal ob die Beziehung in der Spalte `place` der Personen-CSV oder in der Spalte `person` der Orts-CSV steht. Ein `-` vor der ID ist hier nicht erlaubt.
- **Gleicher Entitätstyp** (z. B. Person – Person, Werk – Werk): Die Zeile ist die Ausgangsseite, die Bezeichnung wird also „Zeile *Beziehung* Ziel“ gelesen. Für die Gegenrichtung steht `-` vor der ID. Beispiel in der Zeile von Arthur Schnitzler (2121), Spalte `person`:
  - `r1109:12695` heißt „Arthur Schnitzler *ist Elternteil von* Johann Schnitzler“ (falsch),
  - `r-1109:12695` heißt „Johann Schnitzler *ist Elternteil von* Arthur Schnitzler“ (richtig).

### Prüfungen

- Die Beziehungs-ID muss zu den beiden Entitätstypen passen. `88` (Person – Ort) ist z. B. in der Spalte `work` einer Personen-CSV oder in der Spalte `place` einer Werk-CSV ein Fehler.
- Bestehende Beziehungen werden nie gelöscht oder ersetzt.
- Gibt es schon eine Beziehung desselben Typs zwischen denselben zwei Entitäten mit denselben Datumsangaben, wird keine zweite angelegt. Das gilt auch, wenn dieselbe Beziehung in zwei Dateien steht (z. B. in der Personen- und in der Orts-CSV).
- Hat eine Person schon einen anderen Geburts- oder Sterbeort, wird der neue zusätzlich angelegt und im Fehlerbericht als Warnung ausgegeben.

### Ablauf: zwei Durchgänge

Weil jede Datei auf jede andere verweisen kann, läuft der Import in zwei Durchgängen:

1. **Entitäten:** Alle Dateien werden ohne Beziehungen importiert, in dieser Reihenfolge:
   1. Orte
   2. Personen
   3. Werke
   4. Institutionen
   5. Ereignisse
2. **Beziehungen:** Danach werden die Beziehungsspalten aller Dateien ausgewertet.

So kann jede Beziehung auf eine Entität verweisen, die erst in derselben Lieferung angelegt wird, über deren `domain_uri`.

### Spickzettel: häufige Beziehungstypen

Die Bezeichnung „A → B“ liest sich von der erstgenannten zur zweitgenannten Entität. Wo die ID steht, hängt von der Datei ab: In der CSV der ersten Entität steht sie in der Spalte der zweiten und umgekehrt.

| Beziehung zwischen | ID   | Bezeichnung A → B                      | Gegenrichtung B → A                       | z. B. in |
|--------------------|------|----------------------------------------|-------------------------------------------|----------|
| Person – Ort       | 88   | geboren in                             | Geburtsort von                            | Personen-CSV, Spalte `place` |
| Person – Ort       | 89   | gestorben in                           | Sterbeort von                             | Personen-CSV, Spalte `place` |
| Person – Werk      | 1049 | hat geschaffen                         | geschaffen von                            | Werk-CSV, Spalte `person` |
| Person – Werk      | 5070 | hat geschaffen (Textgrundlage) von     | wurde geschaffen (Textgrundlage) von      | Werk-CSV, Spalte `person` |
| Person – Werk      | 1217 | hat geschaffen (Vertonung)             | wurde geschaffen (Vertonung) von          | Werk-CSV, Spalte `person` |
| Person – Ereignis  | 1256 | mitwirkend                             | hat mitwirkend                            | Ereignis-CSV, Spalte `person` |
| Person – Person    | 1109 | ist Elternteil von                     | ist Kind von                              | Personen-CSV, Spalte `person` |
| Institution – Ort  | 970  | angesiedelt in                         | enthält                                   | Institutionen-CSV, Spalte `place` |
| Institution – Ereignis | 1351 | veranstaltet                       | veranstaltet von                          | Ereignis-CSV, Spalte `institution` |
| Ort – Ereignis     | 1202 | Veranstaltungsort von                  | veranstaltet in                           | Ereignis-CSV, Spalte `place` |
| Ereignis – Werk    | 1201 | ist Aufführung von                     | wurde aufgeführt bei                      | Ereignis-CSV, Spalte `work` |

Alle Beziehungstypen eines Paars liefert die PMB-API, z. B. für Person – Ort: <https://pmb.acdh.oeaw.ac.at/apis/api/vocabularies/personplacerelation/>. Der Pfad ist jeweils `<typ1><typ2>relation`, in dieser Reihenfolge: `person`, `institution`, `place`, `event`, `work`, z. B. `personperson`, `institutionplace`, `placeevent`, `eventwork`, `workwork`.

## 4. Vorlagen nach Entitätstyp

Jede Vorlage enthält die Spalten aus Abschnitt 2 und dazu die typspezifischen Spalten.

### 4.1 Person

| Spalte                 | Pflicht | Mehrfach | Inhalt |
|------------------------|---------|----------|--------|
| `name`                 | ja¹     | nein     | Nachname |
| `first_name`           | ja¹     | nein     | Vorname(n) |
| `gender`               | nein    | nein     | `female`, `male` oder `third gender` |
| `profession`           | nein    | ja       | Berufe (Vokabular *ProfessionType*) |
| `title`                | nein    | ja       | Titel (Vokabular *Title*, z. B. `Baron/Baronin`) |
| `start_date_written`   | nein    | nein     | Geburtsdatum |
| `end_date_written`     | nein    | nein     | Sterbedatum |

¹ Mindestens eines der beiden Felder `name` oder `first_name` muss ausgefüllt sein.

Labeltypen: `label_person_namensvariante_nachname`, `label_person_namensvariante_vorname`, `label_person_geburtsname_nachname`, `label_person_geburtsname-vorname`, `label_person_ehename_nachname`, `label_person_pseudonym`, `label_person_rufname`, `label_person_adoptierter-nachname`, `label_person_geschieden`, `label_person_verwitwet`

Kopfzeile:

```csv
domain,domain_uri,pmb_id,name,first_name,gender,profession,title,start_date_written,end_date_written,uris,person,place,work,institution,event,label_person_pseudonym,label_person_geburtsname_nachname,collection,notes,references,img_url
```

Beispiel (Geburts- und Sterbeort Wien, Vater Johann Schnitzler über die Gegenrichtung von „ist Elternteil von“):

```csv
domain,domain_uri,pmb_id,name,first_name,gender,profession,title,start_date_written,end_date_written,uris,person,place,work,institution,event,label_person_pseudonym,label_person_geburtsname_nachname,collection,notes,references,img_url
schnitzler-briefe,https://schnitzler-briefe.acdh.oeaw.ac.at/pmb2121.html,2121,Schnitzler,Arthur,male,Schriftsteller/Schriftstellerin|Arzt/Ärztin,,1862-05-15,1931-10-21,https://d-nb.info/gnd/118609807|https://www.wikidata.org/entity/Q44331,r-1109:12695,r88:50{1862-05-15}|r89:50{1931-10-21},,,,Anatol,,,,,
```

### 4.2 Ort

| Spalte               | Pflicht | Mehrfach | Inhalt |
|----------------------|---------|----------|--------|
| `name`               | ja      | nein     | Ortsname |
| `kind`               | nein    | nein     | Ortstyp (Vokabular *PlaceType*, z. B. `Besiedelter Ort (A.BSO)`) |
| `coordinates`        | nein    | nein     | Koordinaten als Geo-URI `geo:<breite>,<länge>`, Dezimalzahlen mit Punkt, z. B. `geo:48.20849,16.37208`. Breite -90 bis 90, Länge -180 bis 180. |
| `start_date_written` | nein    | nein     | Gründung bzw. Errichtung |
| `end_date_written`   | nein    | nein     | Auflösung bzw. Abriss |

`coordinates` wird in die PMB-Felder `lat` und `lng` aufgeteilt. Liegt einer der Werte außerhalb des Bereichs, bleiben beide leer. Die Form `geo:…` ist nötig, weil Google Sheets eine einzelne Dezimalzahl wie `48.20849` in `4.820.849` umwandelt.

Labeltypen: `label_ort_namensvariante`, `label_ort_früherer_name`

Kopfzeile:

```csv
domain,domain_uri,pmb_id,name,kind,coordinates,start_date_written,end_date_written,uris,person,place,work,institution,event,label_ort_namensvariante,label_ort_früherer_name,collection,notes,references,img_url
```

Beispiel:

```csv
domain,domain_uri,pmb_id,name,kind,coordinates,start_date_written,end_date_written,uris,person,place,work,institution,event,label_ort_namensvariante,label_ort_früherer_name,collection,notes,references,img_url
wienerschnitzler,,,Wien,Besiedelter Ort (A.BSO),"geo:48.20849,16.37208",,,https://www.geonames.org/2761369|https://www.wikidata.org/entity/Q1741,,,,,,Vienna|Wean,Vindobona,,,,
```

### 4.3 Werk

| Spalte               | Pflicht | Mehrfach | Inhalt |
|----------------------|---------|----------|--------|
| `name`               | ja      | nein     | Titel des Werks |
| `kind`               | nein    | nein     | Werktyp (Vokabular *WorkType*, z. B. `Roman`, `Mehraktiges Drama`, `Gedicht`) |
| `start_date_written` | nein    | nein     | Entstehung bzw. Erscheinen |
| `end_date_written`   | nein    | nein     | Ende der Entstehung, falls ein Zeitraum gemeint ist |

Labeltypen: `label_werk_namensvariante`, `label_werk_arbeitstitel`, `label_werk_unter-diesem-namen-oder-kürzel-veröffentlicht`, `label_werk_bibliografische-angabe`, `label_werk_link`

Kopfzeile:

```csv
domain,domain_uri,pmb_id,name,kind,start_date_written,end_date_written,uris,person,place,work,institution,event,label_werk_namensvariante,label_werk_arbeitstitel,collection,notes,references,img_url
```

Beispiel (Urheber über die GND-URI, die bei Schnitzler bereits in der PMB gespeichert ist):

```csv
domain,domain_uri,pmb_id,name,kind,start_date_written,end_date_written,uris,person,place,work,institution,event,label_werk_namensvariante,label_werk_arbeitstitel,collection,notes,references,img_url
schnitzler-briefe,,,Liebelei,Mehraktiges Drama,1894,,https://d-nb.info/gnd/7522098-2,r1049:https://d-nb.info/gnd/118609807,,,,,,Das arme Mädel,,,,
```

### 4.4 Institution

| Spalte               | Pflicht | Mehrfach | Inhalt |
|----------------------|---------|----------|--------|
| `name`               | ja      | nein     | Name der Institution |
| `kind`               | nein    | nein     | Institutionstyp (Vokabular *InstitutionType*, z. B. `Verlag`, `Zeitschriftenredaktion`) |
| `start_date_written` | nein    | nein     | Gründung |
| `end_date_written`   | nein    | nein     | Auflösung |

Labeltypen: `label_institution_namensvariante`

Kopfzeile:

```csv
domain,domain_uri,pmb_id,name,kind,start_date_written,end_date_written,uris,person,place,work,institution,event,label_institution_namensvariante,collection,notes,references,img_url
```

Beispiel (Sitz Berlin über GeoNames):

```csv
domain,domain_uri,pmb_id,name,kind,start_date_written,end_date_written,uris,person,place,work,institution,event,label_institution_namensvariante,collection,notes,references,img_url
schnitzler-fischer,,,S. Fischer Verlag,Verlag,1886,,https://d-nb.info/gnd/43325-1,,r970:https://www.geonames.org/2950159,,,,S. Fischer|Fischer Verlag,,,,
```

### 4.5 Ereignis

| Spalte               | Pflicht | Mehrfach | Inhalt |
|----------------------|---------|----------|--------|
| `name`               | ja      | nein     | Bezeichnung des Ereignisses |
| `kind`               | nein    | nein     | Ereignistyp (Vokabular *EventType*, z. B. `Uraufführung`, `Vorlesung`, `Konzert`) |
| `start_date_written` | nein    | nein     | Beginn |
| `end_date_written`   | nein    | nein     | Ende (bei eintägigen Ereignissen leer lassen) |

Labeltypen: Für Ereignisse gibt es derzeit keine Labeltypen (Präfix wäre `Ereignis_`). Spalten `label_…` sind deshalb nicht erlaubt.

Kopfzeile:

```csv
domain,domain_uri,pmb_id,name,kind,start_date_written,end_date_written,uris,person,place,work,institution,event,collection,notes,references,img_url
```

Beispiel (Adele Sandrock und Liebelei über die GND, Burgtheater als Ort und als Institution über die PMB-ID):

```csv
domain,domain_uri,pmb_id,name,kind,start_date_written,end_date_written,uris,person,place,work,institution,event,collection,notes,references,img_url
schnitzler-kultur,,,"Uraufführung von Liebelei, Burgtheater, 9.10.1895",Uraufführung,1895-10-09,,,r1256:https://d-nb.info/gnd/118605429{1895-10-09},r1202:14{1895-10-09},r1201:https://d-nb.info/gnd/7522098-2{1895-10-09},r1351:36247{1895-10-09},,,,,
```

## 5. Erlaubte Werte für `domain`

Die Domain muss einer der Kurznamen aus `DOMAIN_MAPPING` in [pmb/settings.py](pmb/settings.py) sein. Diese Liste ist maßgeblich; neue Projekte müssen dort eingetragen werden, bevor importiert wird (das legt auch die Farbe fest).

Derzeit eingetragene Projekt-Domains:

`anno`, `anno-theaterzettel`, `auden-musulin-papers`, `bahr-textverzeichnis`, `bahr-TSN`, `brahms-online`, `burgtheater`, `dla-marbach`, `dritte-walpurgisnacht`, `fackel`, `hanslick-online`, `ibsenstage`, `kraus-vorleser`, `legalkraus`, `oebl`, `oeml`, `pmb`, `schnitzler-bahr`, `schnitzler-briefe`, `schnitzler-fischer`, `schnitzler-interviews`, `schnitzler-kino`, `schnitzler-kultur`, `schnitzler-lektueren`, `schnitzler-mikrofilme`, `schnitzler-tagebuch`, `schnitzler-zeitungen`, `schoenberg-ue`, `schubert-digital`, `semantickraus`, `spielplan-oper`, `thun-korrespondenz`, `tillich-briefe`, `wedekind-korrespondenz`, `wien-wo-es-war`, `wienerschnitzler`, `wiengeschichtewiki`, `zweig-digital`

Normdaten-Domains (`gnd`, `wikidata`, `geonames`, `wikipedia`) sind in der Spalte `domain` nicht erlaubt. Normdaten-URIs gehören in die Spalte `uris`.

Die Domain wirkt beim Import so:

- `domain_uri` wird mit dieser Domain als URI der Entität gespeichert.
- Die Entität wird der Sammlung zugeordnet, deren `related_domain` diese Domain enthält.

## 6. Datumsformate

`start_date_written` und `end_date_written` sowie die Datumsangaben von Beziehungen in `{…}` werden wie bei der Eingabe im Webformular interpretiert. Empfohlen ist ISO-Schreibweise:

| Eingabe                                | Bedeutung                                   |
|----------------------------------------|---------------------------------------------|
| `1862-05-15`                           | genauer Tag                                 |
| `1862-05`                              | Monat (Zeitraum 1.–31.5.1862)               |
| `1862`                                 | Jahr (Zeitraum 1.1.–31.12.1862)             |
| `15.5.1862`                            | genauer Tag, deutsche Schreibweise          |
| `ab 1900`, `bis 1900`                  | offener Zeitraum                            |
| `[5.?] Mai 1900<1900-05-05>`           | geschriebenes Datum: freier Text, gefolgt vom Datum in spitzen Klammern. Angezeigt wird der Text, gerechnet wird mit dem Datum in Klammern. |
| `um 1900<1900-01-01,1895-01-01,1905-12-31>` | freier Text mit Datum, frühestem und spätestem Datum in spitzen Klammern |

## 7. Fehlerbericht

Zeilen, die nicht importiert werden können, werden mit Zeilennummer und Grund in einem Fehlerbericht ausgegeben. Die übrigen Zeilen werden trotzdem importiert. Gründe sind zum Beispiel:

- `domain` fehlt oder ist nicht in `DOMAIN_MAPPING` eingetragen,
- `name` fehlt (bei Personen: `name` und `first_name` fehlen),
- unbekannter oder mehrdeutiger Vokabularwert in `profession`, `title` oder `kind`,
- Labeltyp ohne passendes Präfix für den Entitätstyp,
- unbekannte Spalte (die ganze Datei wird dann nicht importiert),
- `pmb_id` existiert nicht oder gehört zu einem anderen Entitätstyp,
- URIs einer Zeile zeigen auf verschiedene PMB-Entitäten.

Nur als Warnung (die Zeile wird importiert, die Beziehung fehlt oder kommt hinzu):

- eine Beziehung ist nicht wie in Abschnitt 3 aufgebaut (z. B. fehlendes `r` oder `:`, nicht geschlossene `{`),
- die Beziehungs-ID existiert nicht oder passt nicht zu den beiden Entitätstypen, oder sie hat ein `-` bei verschiedenen Entitätstypen,
- ein Ziel kann nicht aufgelöst werden oder zeigt auf eine Entität des falschen Typs,
- ein Datum in `{…}` kann nicht interpretiert werden,
- eine Person hat schon einen anderen Geburts- oder Sterbeort.
