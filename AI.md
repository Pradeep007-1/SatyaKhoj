# Offline text analysis

For a live demo, create a fictional case for Rohan Mehra dated 18 December 2026. In Statements load demo/interview.txt, check both extracted claims and confirm them. Import demo/conversation.txt in Evidence vault as a linked handset. Open Text matches on the overview or Contradictions page. Follow a lead to the source. Compare plans, other speakers and first-person assertions. Text leads are never treated as proof of a device event. Add demo/phone.csv for an independent structured comparison.

A compact MiniLM model ranks related records and compares sentences with example claim types. English, Hindi and Roman Hindi cues identify supported locations, outgoing calls, negatives, dates and time ranges. The message pipeline checks authorship, intent, explicit outgoing call wording and city names. MobileBERT assesses some remaining non-city location statements. Wording, quotation, authorship, and timing can be misclassified. Always review the original. Incoming calls, attendance, payments and arbitrary activities cannot be confirmed from free text by this tool. No cloud API is called. Do not use real case data in this prototype.

Ctrl+K offers exact search plus semantic results on the first 1,000 active events. Text matches checks up to 30 claims and all linked text records within each claim window. All potential mismatches are displayed, with agreement and context leads added to fill three slots when available. It reads message text, email subjects, receipt descriptions and generic Record descriptions. Long passages are truncated for model inference. This is triage and cannot guarantee exhaustive detection.

Models stored in models/
- https://huggingface.co/Xenova/bert-base-NER (people, places and organisations)
- https://huggingface.co/Xenova/all-MiniLM-L6-v2 (onnx/model_quantized.onnx as minilm.onnx, tokenizer.json)
- https://huggingface.co/Xenova/mobilebert-uncased-mnli (onnx/model_quantized.onnx as nli.onnx, tokenizer.json as nli.json)


## Case assistant and graph

Open Case assistant and try “Where was the device between 8 PM and 10 PM?” or “Show potential conflicts”. The assistant uses structured queries plus multilingual semantic retrieval for other questions. It returns records with citations, not free-form conclusions. Use one date (YYYY-MM-DD or DD/MM/YYYY) and explicit AM/PM on each time. Check the applied filters and original text. Unsupported qualifiers can be missed. Location results require linked device records. Text matches do not change structured assessments.

Open Evidence graph. Select a node, then Explore connections to follow the next link. The records below each link open the sources. Shared names and text mentions are leads, not verified identities.

## Import and OCR

When a type is missing, the importer checks populated fields such as SSID, sender and message, or merchant and amount. Check the source inspection panel to see why a label was inferred. Explicit types take priority. An inferred label alone cannot make the structured comparison return support or conflict.

For the first 32 eligible unclassified descriptions per file, MiniLM compares wording with examples of calls, receipts, location fixes and Wi-Fi. Network connection phrases also have an explicit rule. Similarity suggestions require a cosine score of at least 0.56 and a margin of 0.12 over the second category. These are heuristic thresholds. A suggestion leaves the stored record type unchanged.

Add evidence accepts mixed uploads. A JPEG with a readable camera capture time uses EXIF. Other JPEGs and PNGs go to OCR. Use Read screenshot or receipt to force OCR for a photo of a document. Review the text, place, amount and time before saving. Each image creates one contextual entry. Original bytes and unedited OCR are retained.

## Dependencies and tests

Multilingual ranking uses Xenova/paraphrase-multilingual-MiniLM-L12-v2 from Hugging Face (quantized ONNX, tokenizer.json) with explicit language rules. OCR uses tesserocr 2.13.0 and tesseract-ocr/tessdata_fast eng and hin. The supported vocabulary and city aliases are incomplete.

## Synthetic checks

Run the following from the project environment.

- `python -m tests.evaluate_multilingual` checks 120 messages. The latest run flagged 23 of 24 labelled conflicts with zero false flags. The missed example concerned whether anyone received a call, which leaves an attempted call ambiguous.
- `python -m tests.evaluate_chats` checks four chats with 300 messages, including repeated distractors. The first run caught 20 of 20 labelled conflicts with one false flag for a hotel search. After the intent check changed, the same set had no false flags.

Both sets were used during development. They measure regression behaviour on these examples and cannot estimate real-world accuracy. Time references without a date are interpreted on the message date. Review ambiguous language, sender names, OCR output and events near midnight.
