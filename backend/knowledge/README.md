# Adding real agricultural sources
No ICAR/KVK/university documents are bundled. To ingest one, add `<name>.json` here (restart the backend). Files missing any provenance field are rejected and listed in `/api/health` under `knowledge.rejected`.
```json
{"id": "short-unique-id", "title": "<exact title>", "publisher": "<ICAR institute / SAU / KVK>", "url": "<page you read>",
 "date": "<publication date>", "crop": "paddy", "aliases": ["<local crop names>"],
 "text": {"en": "<passage, copied or faithfully summarised from the source>", "hi": "...", "te": "..."}}
```
Only put in text you have read from the cited source. Translations must be reviewed by a speaker before use. Ingested documents are marked verified-source in the app; reviewing the text is still your responsibility.
