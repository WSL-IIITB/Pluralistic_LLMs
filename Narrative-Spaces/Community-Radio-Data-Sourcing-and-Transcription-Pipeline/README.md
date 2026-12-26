# Community Radio Data Sourcing and Transcription Pipeline

Part of **Narrative Spaces** at Web Science Lab, IIIT Bangalore.

Contributors include Ankit Karwasra and Sarthak Goyal. Mentor Aparna M.

Python scripts for discovering public programme pages and feeds, collecting selected spoken programmes, validating audio, retaining source metadata and generating local automatic transcripts. The focus is education, health and agriculture.

The broader source research began with Bengaluru. This implemented radio pilot covers stations across India. `sources.json` is the historical selection of 15 programmes; links and host requirements can change. It is not a fresh availability check.

## Historical results

The October demo collected 15 recordings from six stations (about 5.93 hours), with five recordings per topic. The December 3 follow-up revalidated that archive, compared three identical Hindi clips with two configurations, and expanded full transcript coverage to 71.1 minutes. These are historical results, not guarantees for a fresh run. Automatic drafts and heuristic review flags are not verified accuracy measurements.

## Install

Python 3.11 is recommended. From this folder:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Windows PowerShell activation: `.venv\Scripts\Activate.ps1`.

Install only the additional stages you need:

```bash
# CPU transcription:
python -m pip install -r requirements-transcription.txt
# Apple Silicon transcription and the two-configuration experiment:
python -m pip install -r requirements-apple.txt
# Follow-up HTML report and charts:
python -m pip install -r requirements-report.txt
```

MLX requires macOS on Apple Silicon. The base collector and CPU transcription are separate from that requirement. Supported media hosts may additionally require Node.js on PATH and FFmpeg; install these system tools if yt-dlp reports that they are needed. PyAV handles the direct decoding and remux steps.

## Runtime folders and configuration

Runtime files default to `data/`, relative to this project. `data/` and `followup/results/` are ignored by Git. Source code can be copied to another machine without preserving the original author's paths.

Optional shell variables are documented in `.env.example`. The scripts do not automatically load `.env` files. For example:

```bash
export RADIO_DATA_DIR=/absolute/path/to/your/radio_data
```

`RADIO_DATA_DIR` must contain the manifest, originals and model caches when reusing an existing archive. A legacy manifest can have absolute file paths; those must point to existing local files. Relative `file` and `playback_file` paths are resolved against the data directory. If moving a legacy archive, update its old absolute paths before running it.

## Collection workflow

```bash
# Optional: cache current programme pages/feed metadata (does not download audio).
python discover.py
# Prepare the reviewed selection from the included source catalogue.
python select_recordings.py
# Review data/selected.json, then collect the authorised spoken programmes.
python collect.py
# Optional: make compatible playback copies of CR Connect recordings.
python remux.py
# Summarise actual manifest entries.
python report.py
```

Discovery and selection are separate: discovery caches candidates; selection copies the curated historical list. To use your own list, run `python select_recordings.py --sources path/to/sources.json`. Each entry needs `station`, `topic`, `url` and `method`; preserve page URL, title and language hints where available. Methods supported by the collector are `Public media via yt-dlp`, `RSS enclosure`, and `Public share WebDAV`.

For the Namdu public WebDAV archive, set `RADIO_WEBDAV_USERNAME` to the authorised share identifier and optionally `RADIO_WEBDAV_PASSWORD`. The catalogue links to the station reference. Obtain the archive share identifier separately. Without this setting that entry is recorded as failed; other entries continue. Never commit private credentials.

The collector streams downloads, retries failures, removes partial files, decodes successful files, detects duplicate hashes and records outcomes in `manifest.json` and `collection_log.csv`. It applies no file-size or total-duration cap. It reuses previously downloaded files when their checksums match. Failed entries stay visible in the manifest; inspect them rather than assuming every entry succeeded.

Collect spoken programmes only where access is authorised; public access alone does not grant redistribution rights. The package excludes downloaded recordings and transcripts. Do not use the source list to fetch protected music.

## Transcription

```bash
# Three historical two-minute samples with the multilingual small model:
python transcribe.py
# Full selected Hindi Vaccination Myths episode (Apple Silicon):
python transcribe_cr_connect.py
# Optional automatic review flags for that full transcript:
python review_cr_connect.py
```

The first CPU/model run can download free model weights into `data/models/`. Set `RADIO_OFFLINE=1` to require the cached CPU model. The full Hindi script uses the historical recording ID `e318a71fe346`. Sample JSON stores original-recording timestamps (starting at 30 seconds); full transcripts produce TXT, JSON and SRT. The initial sample script produces TXT, JSON and WAV excerpts. The review script annotates automatic concerns; it does not correct text or establish an error rate.

## December follow-up experiment

This is a specialised reproduction of the original three-Hindi-programme experiment, not a general-purpose ASR benchmark. It requires the collected archive, the earlier full Hindi TXT/JSON/SRT files, cached small and MLX models, and Apple Silicon. Run the initial transcription steps first or supply existing local outputs.

```bash
python followup/run_pilot.py
python followup/build_report.py
```

The experiment runs offline. It uses the original pilot IDs `acac948722de`, `5bbe84c71783` and `e318a71fe346`, extracts the same 30-150 second intervals, compares CPU small and GPU turbo, adds full agriculture/education drafts and retains the prior health transcript. It writes new results under `followup/results/`. Re-running overwrites that result directory's outputs; choose a new `RADIO_RESULTS_DIR` for a separate run.

To select exact cached model snapshots, set `RADIO_SMALL_MODEL` and `RADIO_MLX_MODEL` to their local directories. Otherwise the script uses a snapshot from the expected cache folders. Results include CSV/JSON measurements, TXT/JSON/SRT transcripts and clips. The report builder adds review flags, candidate themes, PNG charts and `Radio_Results.html`. It does not generate the separately authored Excel workbook. The report narrative is tailored to the original pilot; update its explanatory copy when changing the station selection.

Model, engine, precision and hardware differ, so timings compare complete configurations. No human-checked references or word error rate are included. All transcript text, theme suggestions and flags require listening review.

## Files and tools

| Files | Role and tools |
| --- | --- |
| `discover.py` | requests, BeautifulSoup and feedparser for pages/feeds |
| `sources.json`, `select_recordings.py` | Curated programme metadata and runtime selection |
| `collect.py` | requests/yt-dlp collection, PyAV validation, SHA-256 identity checks |
| `config.py` | Portable runtime path configuration and manifest loading |
| `remux.py` | PyAV playback copies without re-encoding |
| `transcribe.py` | faster-whisper CPU samples |
| `transcribe_cr_connect.py` | mlx-whisper full Hindi transcription |
| `review_cr_connect.py`, `report.py` | Review flags and actual collection summary |
| `followup/` | Matched comparison, fuller drafts, charts and review report |

## Tests and limitations

```bash
python -m unittest discover -s tests -v
```

Tests use temporary silent WAV fixtures and mocked HTTP responses: they do not download programmes or models. Packaging checks cover collection failure handling, full decoding, checksums, duplicates, offline reuse, source selection and portable paths. Dependency files list direct compatibility ranges; they are not a transitive lockfile. A fresh installation and live host availability were not tested during packaging. No paid API is used.
