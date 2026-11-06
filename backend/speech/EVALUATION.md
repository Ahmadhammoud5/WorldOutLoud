# Whisper Base: recording evaluation

Status: waiting for paired clean/noisy recordings and independently confirmed
reference transcripts. This is a small pilot, not evidence of general language
or dialect accuracy. No model, dependency, or application-code change is needed.

## Record these sentences

Record each sentence twice: once in a quiet room and once with moderate background
noise. This gives **18 recordings**. Use your own natural voice and normal pace;
read the Arabic as Lebanese dialect, not as formal Arabic.

| ID | Language | Exact sentence |
| --- | --- | --- |
| en01 | English | What is in front of me? |
| en02 | English | How many chairs are on my left? |
| en03 | English | What was written on the door I just passed? |
| fr01 | French | Qu'est-ce qu'il y a devant moi ? |
| fr02 | French | Combien de chaises y a-t-il à ma gauche ? |
| fr03 | French | Qu'est-ce qui était écrit sur la porte que je viens de passer ? |
| arlb01 | Lebanese Arabic | شو في قدّامي؟ |
| arlb02 | Lebanese Arabic | قدّيش في كراسي عَ شمالي؟ |
| arlb03 | Lebanese Arabic | شو كان مكتوب عَ الباب اللي هلّق مرقت من حدّه؟ |

The Arabic questions mean: what is in front of me; how many chairs are on my
left; what was written on the door I just passed. Alternative natural Lebanese
wording is fine if the reference transcript records exactly what was said.

## Recording instructions

1. Use the same phone, microphone, app, and recording settings for every clip.
   iPhone Voice Memos M4A is suitable. Keep each recording below 60 seconds and
   10 MiB; about 3–12 seconds per sentence is enough.
2. Keep the microphone around 20–30 cm away and maintain the same position.
   Leave about half a second before and after speaking. Record only the sentence,
   without an introduction or reading the file ID aloud.
3. For **clean**, use a quiet room. For **noise**, use a fan, steady room noise,
   or existing café/traffic noise played from another device. Keep your voice
   normal and clearly understandable to a listener. Keep the noise source's
   volume and distance fixed for all noisy clips. Do not download noise files.
4. Note the noise source and approximate distance/volume. We are not measuring
   a calibrated signal-to-noise ratio, so label this as subjective moderate noise.
   Avoid using a louder voice only for noisy takes.
5. Name files `en01_clean.m4a`, `en01_noise.m4a`, and so on, following the IDs
   above. Place them in `tests/audio/evaluation/`, which is already ignored by Git.
6. Listen back and write the **actual spoken words** independently of Whisper.
   If you skipped or changed a word, re-record or correct the reference. Include
   `references.txt` with lines such as `en01_clean.m4a: What is in front of me?`.
   State when both versions use exactly the sentence in the table.

Use speakers comfortable with each language. A single speaker is sufficient for
this first pilot; record a speaker ID if more than one person participates.
Natural paired re-recordings can differ in pronunciation and pacing, so their
comparison is practical rather than a controlled noise-only experiment.

## Run the unchanged endpoint

Start one backend process without reload or additional workers for measurement:

```powershell
# Run from your cloned WorldOutLoud repository root.
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Then, in another PowerShell window:

```powershell
# Run from your cloned WorldOutLoud repository root.
curl.exe --max-time 120 -sS 'http://127.0.0.1:8000/transcribe' `
  -F 'audio=@tests/audio/evaluation/en01_clean.m4a;type=audio/mp4'
```

Change the filename for each recording, or upload it through
<http://127.0.0.1:8000/docs>. Keep automatic language detection enabled; do not
change the model or its decoding settings. Close heavy applications and avoid
concurrent `/ask` requests during the timing run.

Record the first request separately as **cold** (it includes model loading).
For the comparison, run each clip three times with the loaded model, one request
at a time, retaining every output and taking the median `transcription_seconds`.
Do not select the best transcription. If repeated outputs differ, record that.
Alternate clean/noisy recordings rather than running all clean clips first.

The endpoint returns processing time, not recording duration or total HTTP latency.
With the original sentence known, compare its words with the output as below.

## Scoring and resource measurements

- Keep both the reference and unmodified recognized text in the record.
- List **substitutions** (incorrect words), **deletions** (missing words), and
  **insertions** (extra words). Optional word error rate is
  `100 * (substitutions + deletions + insertions) / reference_word_count`.
- Use one documented normalization throughout: lowercase English/French;
  replace punctuation, apostrophes, and hyphens with spaces; collapse spaces;
  retain French accents. For Arabic, also remove vowel marks and tatweel, map
  `أ إ آ ٱ` to `ا`, and `ى` to `ي`. Keep the raw spelling as well. State that this
  is a chosen scoring convention rather than a universal Arabic spelling rule.
- Lebanese spelling and clitic spacing vary. Note acceptable dialect spellings
  separately from recognition mistakes; don't silently rewrite the reference
  after seeing the output. Review whether the question's meaning survived.
- Flag changes to direction, number, object, or negation even if the overall word
  error rate is small. A fluent sentence can still ask the wrong question.
- Record detected language independently. Expected general codes are `en`, `fr`,
  and `ar`; `ar` alone does not establish correct Lebanese dialect recognition.
- For resource sampling, measure the backend Python process, excluding Ollama.
  Use process CPU-time change divided by elapsed request time and 16 logical
  processors to report total-machine CPU percentage on this laptop. Also retain
  CPU seconds. Working-set RAM can be sampled using Windows process-memory APIs
  every 20 ms. The baseline below used these APIs through Python's standard
  library, with no additional packages.
- Report sampled peak RAM and distinguish cold from warm timings. RAM includes
  the interpreter, libraries, and model; it is not model weights alone. Sampling
  may miss brief peaks. Background load and measurement overhead affect results.

## Measured baseline: existing English recording

On November 4, 2026, the existing `tests/audio/english.m4a` (7.2747 seconds) was
sent through the real `/transcribe` route using FastAPI's in-process test client.
It used the local Whisper Base model, CPU `int8_float32`, four model CPU threads,
and no Ollama inference. Offline mode was enabled and model/tokenizer download
functions were blocked. No files were downloaded.

Hardware: Intel Core i7-12650H, 16 logical processors. CPU and RAM below are for
the test Python process, including its in-process HTTP client and memory sampler.
This is a local processing baseline rather than a measurement of a separately
running Uvicorn server or phone-to-server latency.

Every trial returned detected language `en` and:

> What is in front of me? Can you describe the objects around me?

The original wording and recording conditions have **not been independently
provided**, so word accuracy, missing/incorrect words, and noise robustness
remain **unscored**. The recognized output is not used as its own reference.

| Trial | State | Transcription s | Request s | CPU s | Mean CPU, total-machine % | Sampled peak RAM MiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | Cold | 1.038 | 1.0433 | 4.2031 | 25.2 | 355.2 |
| 2 | Warm | 0.751 | 0.7540 | 2.9375 | 24.3 | 352.6 |
| 3 | Warm | 0.739 | 0.7425 | 2.9844 | 25.1 | 349.2 |
| 4 | Warm | 0.757 | 0.7605 | 2.9844 | 24.5 | 356.2 |

Warm median transcription time: **0.751 seconds**. These repeats measure timing
and output consistency for one clip, not independent evidence of accuracy.
Raw local measurements: `tests/audio/evaluation/english_baseline.json` (Git-ignored).

## Paired accuracy comparison: awaiting recordings

Each row will include the reference/output text and exact word differences in
addition to the aggregate table. Dashes mean not measured, not zero errors.

| Language | Condition | Clips | Missing / incorrect / extra words | Meaning retained | Detected language | Warm median time | CPU / RAM |
| --- | --- | --- | --- | --- | --- | --- | --- |
| English | Clean | en01–03 | Pending | — | — | — | — |
| English | Moderate noise | en01–03 | Pending | — | — | — | — |
| French | Clean | fr01–03 | Pending | — | — | — | — |
| French | Moderate noise | fr01–03 | Pending | — | — | — | — |
| Lebanese Arabic | Clean | arlb01–03 | Pending | — | — | — | — |
| Lebanese Arabic | Moderate noise | arlb01–03 | Pending | — | — | — | — |

Next input needed: the 18 named recordings, their reference text, noise notes,
and confirmation of the original words in the existing `english.m4a` if it should
also receive an accuracy score. No language-accuracy conclusion is drawn yet.
