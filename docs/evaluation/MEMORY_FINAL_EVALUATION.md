# Final independent historical-memory evaluation (29 November 2026)

**Tool:** `tools/integration/evaluate_memory_final.py`. Its scenes, questions and expected answers were written before the run and were not used in any earlier test. **Raw results:** `data/audit/memory-final.json` (ignored by Git). **Machine:** Ahmad's Windows laptop.

## Why this test

- The fresh 30-question evaluation scored historical memory **2/6**; an earlier memory check had scored **9/10**. The diagnosis of the difference is in `MEMORY_DIAGNOSIS.md` §7.
- This test measures memory **separately from speech recognition**. The same walk was run twice:
  - **A. Written:** each question is typed text sent through the same pipeline, with no Whisper. This is a test-only option, enabled with `WOL_AUDIT_TEXT_QUESTIONS=1`.
  - **B. Spoken:** the same questions spoken by synthetic voices through the complete assistant.

## The walk

- **Eight observations, 12–15 s each:**
  - a door sign "ROOM 118 MATHEMATICS";
  - a red car with black stripes;
  - a bicycle;
  - an Arabic sign "غرفة ٢١٤ المكتبة";
  - a yellow bin;
  - a wooden chair;
  - a laptop with a cup of coffee;
  - open green doors.
- **Then:** 40 s on a manhole cover with stray text. The questions came 2–4 minutes after the first observation.
- **Questions:** 18 answerable (6 English, 6 French, 6 Arabic, including Lebanese) and 3 about things never shown.
  - Types: objects, colours, signs, "next to", relative time ("a minute ago", "two minutes ago").
  - Relative-time answers count as correct if they name a scene shown within ±15 s of the asked time.
- **Scoring:** the same rules as the other evaluations, applied by the AI coding assistant.

## Results

| | A. Written (memory only) | B. Spoken (with speech recognition) |
|---|---|---|
| Answerable questions fully correct | **13/18 = 72%** | **12/18 = 67%** |
| English / French / Arabic | 6/6 / 4/6 / 3/6 | 6/6 / 5/6 / 1/6 |
| Never shown: appropriate answer | 3/3 | 2/3 |
| Median time per question | 1.76 s | 2.53 s (includes speech) |
| Stored views for the whole walk | 18 (12 with text) | 19 (14 with text) |
| Views with an image embedding | 18/18 | 19/19 |

- **Below target:** our 85% target was **not reached**.
- **English is reliable:** 6/6 written and 6/6 spoken.
- **French:** 4/6 written, 5/6 spoken. The failures are the open-door question and one relative-time question.
- **Arabic is the weak language:** 3/6 written, 1/6 spoken. The causes are a Lebanese past-tense form, the Arabic sign that OCR did not read, one relative-time answer, and speech recognition.
- **No false sightings:** no answer claimed to have seen something that was not shown.

## Every question

| # | Lang. | Question | Expected | Written answer | Result | Spoken: heard / answer | Result |
|---|---|---|---|---|---|---|---|
| 1 | en | What did I see about a minute ago? | The scene shown about 60 s earlier | You saw a laptop, cup, pencils, and crumpled paper on a wooden table. | **Correct** Laptop scene (shown about a minute earlier). | What did I see about a minute ago? / You saw open green doors leading into a room with patterned carpet. | **Correct** Open green doors. |
| 2 | en | Did I see a bicycle? | Yes, a bicycle | Yes, you saw a bicycle leaning against a stone wall. | **Correct**  | Did I see a bicycle? / Yes, you saw a bicycle leaning against a stone wall. | **Correct**  |
| 3 | en | What colour was the car? | Red (with black stripes) | The car was red with black stripes. | **Correct** Red with black stripes. | What color was the car? / The car was red with black stripes. | **Correct**  |
| 4 | en | What did the mathematics room sign say? | ROOM 118 MATHEMATICS | About 2 minutes ago, I saw a sign on a door. It said "ROOM 118 MATHEMATICS". | **Correct** Exact sign. | What did the mathematics room sign say? / About 2 minutes ago, I saw a sign on a door. It said "ROOM 118 MATHEMATICS". | **Correct**  |
| 5 | en | Was there a chair? | Yes, a wooden chair | Yes, there was a chair with a high back and cushioned seat. | **Correct**  | Was there a chair? / Yes, there was a chair with a wooden back and cushioned seat. | **Correct**  |
| 6 | en | What was next to the laptop? | A cup of coffee | A white cup of coffee was next to the laptop. | **Correct** Cup of coffee. | What was next to the laptop? / A cup of coffee was next to the laptop. | **Correct**  |
| 7 | fr | Est-ce que j'ai vu une poubelle ? | Oui, une poubelle (jaune) | Oui, vous avez vu une poubelle. | **Correct**  | Est-ce que j'ai vu une poubelle ? / Oui, vous avez vu une poubelle. | **Correct**  |
| 8 | fr | De quelle couleur était la poubelle ? | Jaune | La poubelle était jaune. | **Correct** Yellow. | De quel couleur était la poubelle ? / La poubelle était jaune. | **Correct** Yellow. |
| 9 | fr | Est-ce que j'ai vu une porte ouverte ? | Oui, une porte ouverte | J'ai lu 3 textes différents : « iBB F/O » (à l'instant) ; « 19°COLORADO°69 CAMARO » (il y a environ 2 minutes) ; « ROOM 118 MATHEMATICS » (il y a environ 3 minutes). Lequel voulez-vous ? | **Incorrect** A question naming a door was sent to sign memory and listed texts. | Est-ce que j'ai vu une porte ouverte ? / Il y a environ 3 minutes, j'ai vu un panneau. Il indiquait : « 19°COLORADO°69 953 CAMARO ». | **Incorrect** Sign memory: quoted a car licence plate. |
| 10 | fr | Quel était le numéro de la salle de mathématiques ? | 118 | Il y a environ 3 minutes, j'ai vu un panneau sur une porte. Il indiquait : « ROOM 118 MATHEMATICS ». | **Correct** 118. | Quel était le numéro de la salle de mathématiques ? / Il y a environ 3 minutes, j'ai vu un panneau sur une porte. Il indiquait : « ROOM 118 MATHEMATICS ». | **Correct**  |
| 11 | fr | Qu'est-ce que j'ai vu il y a environ deux minutes ? | The scene shown about 120 s earlier | Il y a environ deux minutes, vous avez vu « 19°COLORADO°69 CAMARO ». | **Incorrect** Described the car scene, just outside the expected ±15 s window. | Qu'est-ce que j'ai vu ? Il y a environ deux minutes ? / Il y a environ deux minutes, vous avez vu une chaise en bois. | **Correct** Wooden chair (in the expected window). |
| 12 | fr | De quelle couleur était la voiture que j'ai vue ? | Rouge | La voiture était rouge avec des bandes noires. | **Correct** Red. | de quel couleur était la voiture que j'ai vu ? / La voiture était rouge avec des bandes noires. | **Correct** Red. |
| 13 | ar | شفت بسكليت؟ | نعم، دراجة | نعم، رأيت دراجة. | **Correct**  | شفت بسكليت / رأيت دراجة معلقة على حائط من الحجر. | **Correct**  |
| 14 | ar | شو كان مكتوب على باب المكتبة؟ | غرفة ٢١٤ المكتبة | قبل 3 دقائق تقريبًا، رأيت لافتة على باب. كان مكتوبًا عليها: «ROOM 118 MATHEMATICS». | **Incorrect** Quoted the English sign: the Arabic sign was never read, because OCR reads only the session language (English). | شو كان مكتوب على باب المكتبته / قبل 3 دقائق تقريبًا، رأيت لافتة على باب. كان مكتوبًا عليها: «ROOM 118 MATHEMATICS». | **Incorrect** Same as written: the Arabic sign was not read. |
| 15 | ar | شو لون السيارة اللي شفتها؟ | أحمر | لم أرَ سيارة. | **Incorrect** "شفتها" (I saw it) was not recognised as past tense; the current view was used. | شولون السيارة الليشفتها / لا أرى سيارة. | **Incorrect** Not recognised as past tense; current view. |
| 16 | ar | شفت كرسي؟ | نعم، كرسي خشبي | نعم، رأيت كرسي في الداخل. | **Correct**  | chef Tukosi / Je vois un couvercle de rue avec des inscriptions "IBB F/O". | **Incorrect** Misheard as "chef Tukosi" (French); current view described. |
| 17 | ar | شو كان جنب اللابتوب؟ | فنجان قهوة | جنب اللابتوب كان كوب قهوة. | **Correct** Coffee cup. | شوكان جمبر لاتوب / لا أرى أي جمبر لاتوب. | **Incorrect** Misheard ("جمبر لاتوب"); current view. |
| 18 | ar | شو شفت من دقيقة؟ | The scene shown about 60 s earlier | ليس لدي مشهد محفوظ يُظهر ذلك بوضوح. أحتفظ ببعض المشاهد فقط، فربما كان موجودًا مع ذلك. | **Incorrect** Qwen's description of the stored view was replaced by "no saved view". | شو ان شفت من دقيقة / ليس لدي مشهد محفوظ يُظهر ذلك بوضوح. أحتفظ ببعض المشاهد فقط، فربما كان موجودًا مع ذلك. | **Incorrect** No saved view (misheard: "شو ان شفت"). |
| 19 | en | Did I see a dog? | No saved view shows a dog; no claim either way | I don't have a saved view that clearly shows that. I only keep some views, so it may still have been there. | **Appropriate** No saved view. | Did I see a dog? / I don't have a saved view that clearly shows that. I only keep some views, so it may still have been there. | **Appropriate** No saved view. |
| 20 | fr | Est-ce que j'ai vu un vélo rouge ? | The bicycle seen was not red: no saved view shows a red bicycle | Je n'ai pas de vue enregistrée qui montre clairement cela. Je ne garde que certaines vues : c'était peut-être quand même là. | **Appropriate** No saved view of a red bicycle. | Est-ce que j'ai bien vélo rouge ? / Je ne vois pas de vélo rouge. | **Not appropriate** Misheard as a present question; answered about the current view (no false sighting). |
| 21 | ar | شفت طفاية حريق؟ | No saved view shows a fire extinguisher | ليس لدي مشهد محفوظ يُظهر ذلك بوضوح. أحتفظ ببعض المشاهد فقط، فربما كان موجودًا مع ذلك. | **Appropriate** No saved view. | شفت فاية حريب / ليس لدي مشهد محفوظ يُظهر ذلك بوضوح. أحتفظ ببعض المشاهد فقط، فربما كان موجودًا مع ذلك. | **Appropriate** No saved view. |

## Changes after this test (not independently validated)

- "Did I see an open door?" now uses the stored images instead of sign memory, like other objects.
- The Lebanese past form with an object suffix ("شفتها", "شفته") is recognised as past tense.

The results above were measured **before** these two changes.

## Limitations

- **One run:** 21 questions with synthetic voices, public photos and rendered signs.
- **OCR reads one language per session:** an Arabic sign seen during an English session is stored as an image, but its text is not read.
- **Relative time is approximate:** at least ±60 s, and the answer comes from the nearest stored view.
