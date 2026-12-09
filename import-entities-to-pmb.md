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

## 1. Allgemeine Regeln

- **Kodierung:** UTF-8 ohne BOM. Texte werden beim Import in Unicode-NFC normalisiert.
- **Feldtrenner:** Komma (`,`).
- **Textbegrenzer:** doppeltes Anführungszeichen (`"`). Ein Anführungszeichen im Wert wird verdoppelt (`""`).
- **Kopfzeile:** Die erste Zeile enthält die Spaltennamen genau so, wie sie unten stehen. Alle Spaltennamen sind klein geschrieben und enthalten keine Leerzeichen. Die Grundspalten folgen den Feldnamen der PMB und verbinden Wörter mit `_` (z. B. `start_date_written`). In Beziehungsspalten sind die Wörter mit `-` verbunden, und nur vor der ID steht ein `_` (z. B. `place-of-birth_88`). Die Reihenfolge der Spalten ist beliebig. Optionale Spalten dürfen fehlen.
- **Mehrere Werte in einer Zelle:** werden mit `|` getrennt, z. B. `Schriftsteller/Schriftstellerin|Arzt/Ärztin`. Leerzeichen vor und nach `|` werden entfernt. Ein `|` darf deshalb in keinem Wert selbst vorkommen.
- **Leere Zelle:** Es gibt keinen Wert. Bei einer Aktualisierung (siehe `pmb_id`) bleibt der bestehende Wert dann unverändert.
- **Eine Zeile = eine Entität.**

## 2. Spalten für alle Entitätstypen

| Spalte               | Pflicht | Mehrfach (`\|`) | Inhalt |
|----------------------|---------|-----------------|--------|
| `domain`             | **ja**  | nein            | Domain des Projekts, für das der Eintrag importiert wird, z. B. `schnitzler-briefe`. Erlaubte Werte siehe Abschnitt 4. |
| `domain_uri`         | empfohlen | ja            | URL der Entität im Projekt, z. B. `https://schnitzler-briefe.acdh.oeaw.ac.at/pmb2121.html`. Wird als URI mit der Domain aus `domain` gespeichert. |
| `pmb_id`             | nein    | nein            | ID einer schon bestehenden PMB-Entität (nur die Zahl, z. B. `2121`). Ist sie gesetzt, wird diese Entität ergänzt statt eine neue angelegt. |
| `name`               | **ja**  | nein            | Hauptname bzw. -titel. Bei Personen der Nachname. |
| `uris`               | nein    | ja              | Normdaten-URIs (GND, Wikidata, GeoNames, ÖBL …). Die Domain jeder URI wird aus ihrer Adresse bestimmt. |
| `start_date_written` | nein    | nein            | Anfangsdatum (Person: Geburt; Ort/Institution: Gründung; Ereignis: Beginn; Werk: Entstehung bzw. Erscheinen). Formate siehe Abschnitt 5. |
| `end_date_written`   | nein    | nein            | Enddatum (Person: Tod; Institution: Auflösung; Ereignis: Ende). |
| `label_<labeltyp>`   | nein    | ja              | Weitere Namen. Für jeden Labeltyp eine eigene Spalte: `label_` und der Name des Labeltyps in Kleinbuchstaben, z. B. `label_person_pseudonym` für den Labeltyp `Person_Pseudonym`. Erlaubt sind nur die Labeltypen mit dem Präfix des Entitätstyps (siehe Vorlagen). |
| Beziehungsspalten    | nein    | je nach Spalte  | Verweise auf andere Entitäten, z. B. `place-of-birth_88`. Siehe „Beziehungen zu anderen Entitäten“. |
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

### Beziehungen zu anderen Entitäten

Beziehungsspalten heißen `<bezeichnung>_<id>`, wobei die Wörter der Bezeichnung mit `-` verbunden sind. Die Zahl nach dem letzten `_` ist die ID des Beziehungstyps in der PMB; nur sie ist für den Import maßgeblich. Wird ein Beziehungstyp in der PMB umbenannt, bleibt der Spaltenname gleich. Erlaubt sind diese Spalten:

| Zeile       | Spalte                        | verweist auf | Beziehungstyp (ID)                                                     | Mehrfach | Datum der Beziehung |
|-------------|-------------------------------|--------------|------------------------------------------------------------------------|----------|---------------------|
| Person      | `place-of-birth_88`           | Ort          | „geboren in“ (88)                                                      | nein     | `start_date_written` der Person |
| Person      | `place-of-death_89`           | Ort          | „gestorben in“ (89)                                                    | nein     | `end_date_written` der Person |
| Werk        | `created-by_1049`             | Person       | „hat geschaffen“ / „geschaffen von“ (1049)                             | ja       | Datum des Werks |
| Werk        | `created-by-text_5070`        | Person       | „hat geschaffen (Textgrundlage) von“ / „wurde geschaffen (Textgrundlage) von“ (5070) | ja | Datum des Werks |
| Werk        | `created-by-sound_1217`       | Person       | „hat geschaffen (Vertonung)“ / „wurde geschaffen (Vertonung) von“ (1217) | ja     | Datum des Werks |
| Institution | `located-in_970`              | Ort          | „angesiedelt in“ (970)                                                 | ja       | keines |
| Ereignis    | `contributors_1256`           | Person       | „mitwirkend“ / „hat mitwirkend“ (1256)                                 | ja       | Datum des Ereignisses |
| Ereignis    | `performance-of_1201`         | Werk         | „ist Aufführung von“ / „wurde aufgeführt bei“ (1201)                   | ja       | Datum des Ereignisses |
| Ereignis    | `place-of-performance_1202`   | Ort          | „Veranstaltungsort von“ / „veranstaltet in“ (1202)                     | ja       | Datum des Ereignisses |
| Ereignis    | `performing-institution_1351` | Institution  | „veranstaltet“ / „veranstaltet von“ (1351)                             | ja       | Datum des Ereignisses |

„Datum des Werks“ bzw. „Datum des Ereignisses“ heißt: `start_date_written` und `end_date_written` der Zeile werden für die Beziehung übernommen.

In Beziehungsspalten steht keine Bezeichnung, denn Namen sind nicht eindeutig. Stattdessen steht dort ein Verweis in einer dieser Formen:

| Form                       | Beispiel |
|----------------------------|----------|
| PMB-ID                     | `50` |
| PMB-URI                    | `https://pmb.acdh.oeaw.ac.at/entity/50/` |
| Normdaten-URI              | `https://www.geonames.org/2761369`, `https://d-nb.info/gnd/118609807` |
| Projekt-URI (`domain_uri`) | `https://schnitzler-briefe.acdh.oeaw.ac.at/pmb50.html` |

Der Verweis wird so aufgelöst:

1. Ist es eine PMB-ID oder eine URI, die schon in der PMB gespeichert ist, wird die zugehörige Entität verwendet. Sie muss den Typ haben, den die Spalte verlangt (Spalte „verweist auf“).
2. Ist es eine GND-, Wikidata- oder GeoNames-URI, die noch nicht in der PMB gespeichert ist, wird die Entität aus den Normdaten neu angelegt.
3. Sonst kann der Verweis nicht aufgelöst werden. Die Entität der Zeile wird trotzdem importiert, nur die Beziehung fehlt, und der Verweis wird im Fehlerbericht ausgegeben.

Bestehende Beziehungen werden nie gelöscht oder ersetzt. Gibt es schon eine Beziehung desselben Typs zwischen denselben zwei Entitäten, wird keine zweite angelegt. Hat eine Person schon einen anderen Geburts- oder Sterbeort, wird der neue zusätzlich angelegt und im Fehlerbericht als Warnung ausgegeben.

### Reihenfolge beim Import

Damit Verweise auf neu importierte Entitäten aufgelöst werden können, werden die Dateien in dieser Reihenfolge importiert:

1. Orte
2. Personen (verweisen auf Orte)
3. Werke (verweisen auf Personen)
4. Institutionen (verweisen auf Orte)
5. Ereignisse (verweisen auf Personen, Werke, Orte und Institutionen)

Eine Entität, die erst in derselben Lieferung angelegt wird, kann über ihre `domain_uri` angesprochen werden: Ein Werk verweist dann in `created-by_1049` auf die `domain_uri` der Person aus der Personen-Datei.

### Vokabulare

In den Spalten `profession`, `title` und `kind` muss der Wert genau einem Eintrag im jeweiligen PMB-Vokabular entsprechen, inklusive Groß- und Kleinschreibung und eventueller Kürzel in Klammern (z. B. `Besiedelter Ort (A.BSO)`). Statt des Namens kann auch die ID des Vokabulareintrags angegeben werden. Das ist bei mehrdeutigen Namen nötig, etwa bei Berufen, die mehrfach vorkommen. Unbekannte Werte werden **nicht** neu angelegt, sondern im Fehlerbericht ausgegeben.

## 3. Vorlagen nach Entitätstyp

### 3.1 Person

| Spalte                 | Pflicht | Mehrfach | Inhalt |
|------------------------|---------|----------|--------|
| `name`                 | ja¹     | nein     | Nachname |
| `first_name`           | ja¹     | nein     | Vorname(n) |
| `gender`               | nein    | nein     | `female`, `male` oder `third gender` |
| `profession`           | nein    | ja       | Berufe (Vokabular *ProfessionType*) |
| `title`                | nein    | ja       | Titel (Vokabular *Title*, z. B. `Baron/Baronin`) |
| `start_date_written`   | nein    | nein     | Geburtsdatum |
| `end_date_written`     | nein    | nein     | Sterbedatum |
| `place-of-birth_88`    | nein    | nein     | Geburtsort (Verweis auf einen Ort): „geboren in“ |
| `place-of-death_89`    | nein    | nein     | Sterbeort (Verweis auf einen Ort): „gestorben in“ |

¹ Mindestens eines der beiden Felder `name` oder `first_name` muss ausgefüllt sein.

Labeltypen: `label_person_namensvariante_nachname`, `label_person_namensvariante_vorname`, `label_person_geburtsname_nachname`, `label_person_geburtsname-vorname`, `label_person_ehename_nachname`, `label_person_pseudonym`, `label_person_rufname`, `label_person_adoptierter-nachname`, `label_person_geschieden`, `label_person_verwitwet`

Kopfzeile:

```csv
domain,domain_uri,pmb_id,name,first_name,gender,profession,title,start_date_written,end_date_written,place-of-birth_88,place-of-death_89,uris,label_person_pseudonym,label_person_geburtsname_nachname,collection,notes,references,img_url
```

Beispiel (Geburts- und Sterbeort Wien, einmal über die PMB-ID, einmal über GeoNames):

```csv
domain,domain_uri,pmb_id,name,first_name,gender,profession,title,start_date_written,end_date_written,place-of-birth_88,place-of-death_89,uris,label_person_pseudonym,label_person_geburtsname_nachname,collection,notes,references,img_url
schnitzler-briefe,https://schnitzler-briefe.acdh.oeaw.ac.at/pmb2121.html,2121,Schnitzler,Arthur,male,Schriftsteller/Schriftstellerin|Arzt/Ärztin,,1862-05-15,1931-10-21,50,https://www.geonames.org/2761369,https://d-nb.info/gnd/118609807|https://www.wikidata.org/entity/Q44331,Anatol,,,,,
```

### 3.2 Ort

| Spalte               | Pflicht | Mehrfach | Inhalt |
|----------------------|---------|----------|--------|
| `name`               | ja      | nein     | Ortsname |
| `kind`               | nein    | nein     | Ortstyp (Vokabular *PlaceType*, z. B. `Besiedelter Ort (A.BSO)`) |
| `lat`                | nein    | nein     | Breitengrad als Dezimalzahl mit Punkt, -90 bis 90 (z. B. `48.20849`) |
| `lng`                | nein    | nein     | Längengrad als Dezimalzahl mit Punkt, -180 bis 180 (z. B. `16.37208`) |
| `start_date_written` | nein    | nein     | Gründung bzw. Errichtung |
| `end_date_written`   | nein    | nein     | Auflösung bzw. Abriss |

`lat` und `lng` werden nur gemeinsam gespeichert. Fehlt einer der beiden Werte oder liegt er außerhalb des Bereichs, bleiben beide leer.

Beziehungsspalten: keine.

Labeltypen: `label_ort_namensvariante`, `label_ort_früherer_name`

Kopfzeile:

```csv
domain,domain_uri,pmb_id,name,kind,lat,lng,start_date_written,end_date_written,uris,label_ort_namensvariante,label_ort_früherer_name,collection,notes,references,img_url
```

Beispiel:

```csv
domain,domain_uri,pmb_id,name,kind,lat,lng,start_date_written,end_date_written,uris,label_ort_namensvariante,label_ort_früherer_name,collection,notes,references,img_url
wienerschnitzler,,,Wien,Besiedelter Ort (A.BSO),48.20849,16.37208,,,https://www.geonames.org/2761369|https://www.wikidata.org/entity/Q1741,Vienna|Wean,Vindobona,,,,
```

### 3.3 Institution

| Spalte               | Pflicht | Mehrfach | Inhalt |
|----------------------|---------|----------|--------|
| `name`               | ja      | nein     | Name der Institution |
| `kind`               | nein    | nein     | Institutionstyp (Vokabular *InstitutionType*, z. B. `Verlag`, `Zeitschriftenredaktion`) |
| `start_date_written` | nein    | nein     | Gründung |
| `end_date_written`   | nein    | nein     | Auflösung |
| `located-in_970`     | nein    | ja       | Sitz (Verweise auf Orte): „angesiedelt in“ |

Labeltypen: `label_institution_namensvariante`

Kopfzeile:

```csv
domain,domain_uri,pmb_id,name,kind,start_date_written,end_date_written,located-in_970,uris,label_institution_namensvariante,collection,notes,references,img_url
```

Beispiel (Sitz Berlin über GeoNames):

```csv
domain,domain_uri,pmb_id,name,kind,start_date_written,end_date_written,located-in_970,uris,label_institution_namensvariante,collection,notes,references,img_url
schnitzler-fischer,,,S. Fischer Verlag,Verlag,1886,,https://www.geonames.org/2950159,https://d-nb.info/gnd/43325-1,S. Fischer|Fischer Verlag,,,,
```

### 3.4 Ereignis

| Spalte               | Pflicht | Mehrfach | Inhalt |
|----------------------|---------|----------|--------|
| `name`               | ja      | nein     | Bezeichnung des Ereignisses |
| `kind`               | nein    | nein     | Ereignistyp (Vokabular *EventType*, z. B. `Uraufführung`, `Vorlesung`, `Konzert`) |
| `start_date_written` | nein    | nein     | Beginn |
| `end_date_written`   | nein    | nein     | Ende (bei eintägigen Ereignissen leer lassen) |
| `contributors_1256`  | nein    | ja       | Mitwirkende (Verweise auf Personen): „mitwirkend“ |
| `performance-of_1201` | nein   | ja       | aufgeführte Werke (Verweise auf Werke): „ist Aufführung von“ |
| `place-of-performance_1202` | nein | ja   | Veranstaltungsorte (Verweise auf Orte): „Veranstaltungsort von“ |
| `performing-institution_1351` | nein | ja | Veranstalter (Verweise auf Institutionen): „veranstaltet“ |

Labeltypen: Für Ereignisse gibt es derzeit keine Labeltypen (Präfix wäre `Ereignis_`). Spalten `label_…` sind deshalb nicht erlaubt.

Kopfzeile:

```csv
domain,domain_uri,pmb_id,name,kind,start_date_written,end_date_written,contributors_1256,performance-of_1201,place-of-performance_1202,performing-institution_1351,uris,collection,notes,references,img_url
```

Beispiel (Adele Sandrock und Liebelei über die GND, Burgtheater als Ort und als Institution über die PMB-ID):

```csv
domain,domain_uri,pmb_id,name,kind,start_date_written,end_date_written,contributors_1256,performance-of_1201,place-of-performance_1202,performing-institution_1351,uris,collection,notes,references,img_url
schnitzler-kultur,,,"Uraufführung von Liebelei, Burgtheater, 9.10.1895",Uraufführung,1895-10-09,,https://d-nb.info/gnd/118605429,https://d-nb.info/gnd/7522098-2,14,36247,,,,,
```

### 3.5 Werk

| Spalte               | Pflicht | Mehrfach | Inhalt |
|----------------------|---------|----------|--------|
| `name`               | ja      | nein     | Titel des Werks |
| `kind`               | nein    | nein     | Werktyp (Vokabular *WorkType*, z. B. `Roman`, `Mehraktiges Drama`, `Gedicht`) |
| `start_date_written` | nein    | nein     | Entstehung bzw. Erscheinen |
| `end_date_written`   | nein    | nein     | Ende der Entstehung, falls ein Zeitraum gemeint ist |
| `created-by_1049`    | nein    | ja       | Urheber:innen (Verweise auf Personen): „geschaffen von“ |
| `created-by-text_5070` | nein  | ja       | Urheber:innen der Textgrundlage (Verweise auf Personen): „wurde geschaffen (Textgrundlage) von“ |
| `created-by-sound_1217` | nein | ja       | Urheber:innen der Vertonung (Verweise auf Personen): „wurde geschaffen (Vertonung) von“ |

Labeltypen: `label_werk_namensvariante`, `label_werk_arbeitstitel`, `label_werk_unter-diesem-namen-oder-kürzel-veröffentlicht`, `label_werk_bibliografische-angabe`, `label_werk_link`

Kopfzeile:

```csv
domain,domain_uri,pmb_id,name,kind,start_date_written,end_date_written,created-by_1049,created-by-text_5070,created-by-sound_1217,uris,label_werk_namensvariante,label_werk_arbeitstitel,collection,notes,references,img_url
```

Beispiel (Urheber über die GND-URI, die bei Schnitzler bereits in der PMB gespeichert ist):

```csv
domain,domain_uri,pmb_id,name,kind,start_date_written,end_date_written,created-by_1049,created-by-text_5070,created-by-sound_1217,uris,label_werk_namensvariante,label_werk_arbeitstitel,collection,notes,references,img_url
schnitzler-briefe,,,Liebelei,Mehraktiges Drama,1894,,https://d-nb.info/gnd/118609807,,,https://d-nb.info/gnd/7522098-2,,Das arme Mädel,,,,
```

## 4. Erlaubte Werte für `domain`

Die Domain muss einer der Kurznamen aus `DOMAIN_MAPPING` in [pmb/settings.py](pmb/settings.py) sein. Diese Liste ist maßgeblich; neue Projekte müssen dort eingetragen werden, bevor importiert wird (das legt auch die Farbe fest).

Derzeit eingetragene Projekt-Domains:

`anno`, `anno-theaterzettel`, `auden-musulin-papers`, `bahr-textverzeichnis`, `bahr-TSN`, `brahms-online`, `burgtheater`, `dla-marbach`, `dritte-walpurgisnacht`, `fackel`, `hanslick-online`, `ibsenstage`, `kraus-vorleser`, `legalkraus`, `oebl`, `oeml`, `pmb`, `schnitzler-bahr`, `schnitzler-briefe`, `schnitzler-fischer`, `schnitzler-interviews`, `schnitzler-kino`, `schnitzler-kultur`, `schnitzler-lektueren`, `schnitzler-mikrofilme`, `schnitzler-tagebuch`, `schnitzler-zeitungen`, `schoenberg-ue`, `schubert-digital`, `semantickraus`, `spielplan-oper`, `thun-korrespondenz`, `tillich-briefe`, `wedekind-korrespondenz`, `wien-wo-es-war`, `wienerschnitzler`, `wiengeschichtewiki`, `zweig-digital`

Normdaten-Domains (`gnd`, `wikidata`, `geonames`, `wikipedia`) sind in der Spalte `domain` nicht erlaubt. Normdaten-URIs gehören in die Spalte `uris`.

Die Domain wirkt beim Import so:

- `domain_uri` wird mit dieser Domain als URI der Entität gespeichert.
- Die Entität wird der Sammlung zugeordnet, deren `related_domain` diese Domain enthält.

## 5. Datumsformate

`start_date_written` und `end_date_written` werden wie bei der Eingabe im Webformular interpretiert. Empfohlen ist ISO-Schreibweise:

| Eingabe                                | Bedeutung                                   |
|----------------------------------------|---------------------------------------------|
| `1862-05-15`                           | genauer Tag                                 |
| `1862-05`                              | Monat (Zeitraum 1.–31.5.1862)               |
| `1862`                                 | Jahr (Zeitraum 1.1.–31.12.1862)             |
| `15.5.1862`                            | genauer Tag, deutsche Schreibweise          |
| `ab 1900`, `bis 1900`                  | offener Zeitraum                            |
| `um 1900<1900-01-01,1895-01-01,1905-12-31>` | freier Text mit Datum, frühestem und spätestem Datum in spitzen Klammern |

## 6. Fehlerbericht

Zeilen, die nicht importiert werden können, werden mit Zeilennummer und Grund in einem Fehlerbericht ausgegeben. Die übrigen Zeilen werden trotzdem importiert. Gründe sind zum Beispiel:

- `domain` fehlt oder ist nicht in `DOMAIN_MAPPING` eingetragen,
- `name` fehlt (bei Personen: `name` und `first_name` fehlen),
- unbekannter oder mehrdeutiger Vokabularwert in `profession`, `title` oder `kind`,
- Labeltyp ohne passendes Präfix für den Entitätstyp,
- unbekannte Spalte, z. B. eine Beziehungsspalte, die für den Entitätstyp nicht vorgesehen ist (die ganze Datei wird dann nicht importiert),
- `pmb_id` existiert nicht oder gehört zu einem anderen Entitätstyp,
- URIs einer Zeile zeigen auf verschiedene PMB-Entitäten.

Nur als Warnung (die Zeile wird importiert, die Beziehung fehlt oder kommt hinzu):

- ein Verweis in einer Beziehungsspalte kann nicht aufgelöst werden oder zeigt auf eine Entität des falschen Typs,
- eine Person hat schon einen anderen Geburts- oder Sterbeort.
