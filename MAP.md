# India location history

Use a new fictional case dated 18 December 2026. The default zone is India Standard Time. Record “I was in Delhi from 7 PM to 11 PM.” Import demo/india-history.json through Evidence vault. Select Linked to subject for this synthetic handset. Open Details → View map. The last fix occurs on 19 December at 00:18 IST. Click a pin or step through the readings. India zooms out, Fit returns to all points. Street tiles are optional and disclose the viewed area to OpenStreetMap.

## Search and coverage

Use the magnifying glass on the map to search by place name. Narrow common names by state or territory. Search results are reference points only. Purple pins do not enter the evidence register. Use the expand control for full screen. Source and date filters appear when multiple coordinate files or days are present. Grey pins are unlinked or excluded. The offline map is generalised and excludes street-level coverage.

The map check sampled one different settlement in each of the 36 regional polygons. Data coverage varies, and boundaries are illustrative. No official accuracy certification is implied.

## Interpretation

The sample case uses illustrative pins around Mumbai. Importing coordinates replaces that illustration. Points show recorded devices, including unlinked records. Dashed lines join successive linked readings in the same file. The positions between them are unknown. Near identifies a nearby town or locality. A separate GeoNames lookup includes 549,026 records across 36 regions, with context within 20 km. The older 7,103-town index remains the basis for distance flags. This is an approximate nearest-centre lookup. It does not resolve street addresses or determine municipal boundaries.

For a GPS point lacking a location label, only a uniquely indexed city in the claim can trigger a distance flag. A reading more than 50 km from that centre after accounting for supplied accuracy triggers a potential conflict. This demo heuristic is not a validated forensic threshold. A nearby point cannot prove presence. Explicit GPS and Wi-Fi labels are compared separately. Always review the original timestamp, source and place aliases.

Import CSV, flat JSON, Google locations (latitudeE7, longitudeE7), timelineObjects, supported semanticSegments visits, trip endpoints, timelinePath points, rawSignals position entries and GeoJSON Point features. Timestamps may be ISO with offsets, epoch seconds/milliseconds or dated local times. Missing offsets use the case zone. Limits are 12 MB per request and 5,000 events per file. Not every Google export variant is supported. Keep source files. Location text alone never creates a GPS fix.

BERT entity recognition extracts possible names, organisations and places from up to 150 text records per new file. It processes the first 600 characters or 128 tokens per record. Text mentions are clues only. Times and source references use parsers for traceability. Existing evidence is not rewritten. JPEG coordinates require GPS EXIF tags. Reviewed OCR entries are contextual and never create GPS pins.

## Local assets and attribution

- Map renderer Leaflet 1.9.4, bundled license in public/leaflet-LICENSE.txt.
- Land, urban areas, roads, rivers and lakes are simplified Natural Earth 1:10m data. https://www.naturalearthdata.com/
- Indian populated places are a filtered GeoNames IN dataset, CC BY 4.0. https://www.geonames.org/export/ and https://creativecommons.org/licenses/by/4.0/
- Generalised DataMeet state outlines from https://github.com/datameet/maps/tree/master/States under CC BY 2.5 India https://creativecommons.org/licenses/by/2.5/in/ . For orientation only. Boundaries may be outdated.
- Optional online tiles © OpenStreetMap contributors https://www.openstreetmap.org/copyright
- Local entity recognition uses https://huggingface.co/Xenova/bert-base-NER model_quantized.onnx, config.json and tokenizer.json saved under models/ner*.

## Automatic place matching

An amber diamond marks an approximate place centre, a pink diamond marks a text mention and a circle marks supplied coordinates. The blue ring is the centre of an active location claim covering the selected record. Dotted comparison lines and distances are straight-line estimates, not routes. Neither approximate points nor text mentions add GPS coordinates to an original or change the rule assessment.

Matching uses the local populated-place index, optional state qualifiers and known aliases. A unique exact match or a dominant city (population at least 100,000 and at least twenty times the runner-up) may be shown. Duplicate names without a clear match remain unresolved. Address and text recognition is partial. Verify the source before using the suggested place. Use city and state columns or a quoted city, state label for ambiguous names. Timestamps are required.
