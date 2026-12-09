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
- **Kopfzeile:** Die erste Zeile enthält die Spaltennamen genau so, wie sie unten stehen (Kleinschreibung, Unterstrich). Die Reihenfolge der Spalten ist beliebig. Optionale Spalten dürfen fehlen.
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
| `label:<Labeltyp>`   | nein    | ja              | Weitere Namen. Für jeden Labeltyp eine eigene Spalte, z. B. `label:Person_Pseudonym`. Erlaubt sind nur die Labeltypen mit dem Präfix des Entitätstyps (siehe Vorlagen). |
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

### Verweise auf andere Entitäten (Beziehungen)

Einige Spalten legen eine Beziehung zu einer anderen Entität an: `birth_place` und `death_place` bei Personen, `created_by` bei Werken. In diesen Spalten steht keine Bezeichnung, denn Namen sind nicht eindeutig. Stattdessen steht dort ein Verweis in einer dieser Formen:

| Form                       | Beispiel |
|----------------------------|----------|
| PMB-ID                     | `50` |
| PMB-URI                    | `https://pmb.acdh.oeaw.ac.at/entity/50/` |
| Normdaten-URI              | `https://www.geonames.org/2761369`, `https://d-nb.info/gnd/118609807` |
| Projekt-URI (`domain_uri`) | `https://schnitzler-briefe.acdh.oeaw.ac.at/pmb50.html` |

Der Verweis wird so aufgelöst:

1. Ist es eine PMB-ID oder eine URI, die schon in der PMB gespeichert ist, wird die zugehörige Entität verwendet. Sie muss den passenden Typ haben (Ort bzw. Person).
2. Ist es eine GND-, Wikidata- oder GeoNames-URI, die noch nicht in der PMB gespeichert ist, wird die Entität aus den Normdaten neu angelegt.
3. Sonst kann der Verweis nicht aufgelöst werden. Die Entität der Zeile wird trotzdem importiert, nur die Beziehung fehlt, und der Verweis wird im Fehlerbericht ausgegeben.

Die Beziehungstypen sind nicht frei wählbar. Der Import verwendet die Typen, die in [pmb/settings.py](pmb/settings.py) festgelegt sind:

| Spalte        | Beziehung                     | Beziehungstyp (Einstellung, ID)   | Datum der Beziehung |
|---------------|-------------------------------|-----------------------------------|---------------------|
| `birth_place` | Person – Ort                  | „geboren in“ (`BIRTH_REL`, 88)    | `start_date_written` der Person |
| `death_place` | Person – Ort                  | „gestorben in“ (`DEATH_REL`, 89)  | `end_date_written` der Person |
| `created_by`  | Person – Werk                 | „hat geschaffen“ / „geschaffen von“ (`AUTHOR_RELS`, 1049) | `start_date_written` und `end_date_written` des Werks |

Bestehende Beziehungen werden nie gelöscht oder ersetzt. Gibt es schon eine Beziehung desselben Typs zwischen denselben zwei Entitäten, wird keine zweite angelegt. Hat eine Person schon einen anderen Geburts- oder Sterbeort, wird der neue zusätzlich angelegt und im Fehlerbericht als Warnung ausgegeben.

### Reihenfolge beim Import

Damit Verweise auf neu importierte Entitäten aufgelöst werden können, werden die Dateien in dieser Reihenfolge importiert:

1. Orte
2. Personen (Verweise auf Orte in `birth_place`, `death_place`)
3. Institutionen
4. Ereignisse
5. Werke (Verweise auf Personen in `created_by`)

Eine Entität, die erst in derselben Lieferung angelegt wird, kann über ihre `domain_uri` angesprochen werden: Ein Werk verweist dann in `created_by` auf die `domain_uri` der Person aus der Personen-Datei.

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
| `birth_place`          | nein    | nein     | Geburtsort als Verweis auf einen Ort; legt die Beziehung „geboren in“ an |
| `death_place`          | nein    | nein     | Sterbeort als Verweis auf einen Ort; legt die Beziehung „gestorben in“ an |

¹ Mindestens eines der beiden Felder `name` oder `first_name` muss ausgefüllt sein.

Labeltypen: `label:Person_Namensvariante_Nachname`, `label:Person_Namensvariante_Vorname`, `label:Person_Geburtsname_Nachname`, `label:Person_Geburtsname-Vorname`, `label:Person_Ehename_Nachname`, `label:Person_Pseudonym`, `label:Person_Rufname`, `label:Person_Adoptierter-Nachname`, `label:Person_Geschieden`, `label:Person_Verwitwet`

Kopfzeile:

```csv
domain,domain_uri,pmb_id,name,first_name,gender,profession,title,start_date_written,end_date_written,birth_place,death_place,uris,label:Person_Pseudonym,label:Person_Geburtsname_Nachname,collection,notes,references,img_url
```

Beispiel:

```csv
domain,domain_uri,pmb_id,name,first_name,gender,profession,title,start_date_written,end_date_written,birth_place,death_place,uris,label:Person_Pseudonym,label:Person_Geburtsname_Nachname,collection,notes,references,img_url
schnitzler-briefe,https://schnitzler-briefe.acdh.oeaw.ac.at/pmb2121.html,2121,Schnitzler,Arthur,male,Schriftsteller/Schriftstellerin|Arzt/Ärztin,,1862-05-15,1931-10-21,https://www.geonames.org/2761369,https://www.geonames.org/2761369,https://d-nb.info/gnd/118609807|https://www.wikidata.org/entity/Q44331,Anatol,,,,,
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

Labeltypen: `label:Ort_Namensvariante`, `label:Ort_Früherer_Name`

Kopfzeile:

```csv
domain,domain_uri,pmb_id,name,kind,lat,lng,start_date_written,end_date_written,uris,label:Ort_Namensvariante,label:Ort_Früherer_Name,collection,notes,references,img_url
```

Beispiel:

```csv
domain,domain_uri,pmb_id,name,kind,lat,lng,start_date_written,end_date_written,uris,label:Ort_Namensvariante,label:Ort_Früherer_Name,collection,notes,references,img_url
wienerschnitzler,,,Wien,Besiedelter Ort (A.BSO),48.20849,16.37208,,,https://www.geonames.org/2761369|https://www.wikidata.org/entity/Q1741,Vienna|Wean,Vindobona,,,,
```

### 3.3 Institution

| Spalte               | Pflicht | Mehrfach | Inhalt |
|----------------------|---------|----------|--------|
| `name`               | ja      | nein     | Name der Institution |
| `kind`               | nein    | nein     | Institutionstyp (Vokabular *InstitutionType*, z. B. `Verlag`, `Zeitschriftenredaktion`) |
| `start_date_written` | nein    | nein     | Gründung |
| `end_date_written`   | nein    | nein     | Auflösung |

Labeltypen: `label:Institution_Namensvariante`

Kopfzeile:

```csv
domain,domain_uri,pmb_id,name,kind,start_date_written,end_date_written,uris,label:Institution_Namensvariante,collection,notes,references,img_url
```

Beispiel:

```csv
domain,domain_uri,pmb_id,name,kind,start_date_written,end_date_written,uris,label:Institution_Namensvariante,collection,notes,references,img_url
schnitzler-fischer,,,S. Fischer Verlag,Verlag,1886,,https://d-nb.info/gnd/2024794-1,S. Fischer|Fischer Verlag,,,,
```

### 3.4 Ereignis

| Spalte               | Pflicht | Mehrfach | Inhalt |
|----------------------|---------|----------|--------|
| `name`               | ja      | nein     | Bezeichnung des Ereignisses |
| `kind`               | nein    | nein     | Ereignistyp (Vokabular *EventType*, z. B. `Uraufführung`, `Vorlesung`, `Konzert`) |
| `start_date_written` | nein    | nein     | Beginn |
| `end_date_written`   | nein    | nein     | Ende (bei eintägigen Ereignissen leer lassen) |

Labeltypen: Für Ereignisse gibt es derzeit keine Labeltypen (Präfix wäre `Ereignis_`). Spalten `label:…` sind deshalb nicht erlaubt.

Kopfzeile:

```csv
domain,domain_uri,pmb_id,name,kind,start_date_written,end_date_written,uris,collection,notes,references,img_url
```

Beispiel:

```csv
domain,domain_uri,pmb_id,name,kind,start_date_written,end_date_written,uris,collection,notes,references,img_url
schnitzler-kultur,,,"Uraufführung von Liebelei, Burgtheater, 9.10.1895",Uraufführung,1895-10-09,,,,,,
```

### 3.5 Werk

| Spalte               | Pflicht | Mehrfach | Inhalt |
|----------------------|---------|----------|--------|
| `name`               | ja      | nein     | Titel des Werks |
| `kind`               | nein    | nein     | Werktyp (Vokabular *WorkType*, z. B. `Roman`, `Mehraktiges Drama`, `Gedicht`) |
| `start_date_written` | nein    | nein     | Entstehung bzw. Erscheinen |
| `end_date_written`   | nein    | nein     | Ende der Entstehung, falls ein Zeitraum gemeint ist |
| `created_by`         | nein    | ja       | Urheber:innen als Verweise auf Personen; legt je Person die Beziehung „geschaffen von“ an |

Labeltypen: `label:Werk_Namensvariante`, `label:Werk_Arbeitstitel`, `label:Werk_unter-diesem-Namen-oder-Kürzel-veröffentlicht`, `label:Werk_Bibliografische-Angabe`, `label:Werk_Link`

Kopfzeile:

```csv
domain,domain_uri,pmb_id,name,kind,start_date_written,end_date_written,created_by,uris,label:Werk_Namensvariante,label:Werk_Arbeitstitel,collection,notes,references,img_url
```

Beispiel (Urheber über die GND-URI, die bei Schnitzler bereits in der PMB gespeichert ist):

```csv
domain,domain_uri,pmb_id,name,kind,start_date_written,end_date_written,created_by,uris,label:Werk_Namensvariante,label:Werk_Arbeitstitel,collection,notes,references,img_url
schnitzler-briefe,,,Liebelei,Mehraktiges Drama,1894,,https://d-nb.info/gnd/118609807,https://d-nb.info/gnd/4271929-9,,Das arme Mädel,,,,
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
- `pmb_id` existiert nicht oder gehört zu einem anderen Entitätstyp,
- URIs einer Zeile zeigen auf verschiedene PMB-Entitäten.

Nur als Warnung (die Zeile wird importiert, die Beziehung fehlt oder kommt hinzu):

- ein Verweis in `birth_place`, `death_place` oder `created_by` kann nicht aufgelöst werden oder zeigt auf eine Entität des falschen Typs,
- eine Person hat schon einen anderen Geburts- oder Sterbeort.
