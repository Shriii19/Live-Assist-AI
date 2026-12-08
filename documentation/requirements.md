# Live Assist AI project phases

Build a Windows technician workstation that can listen to an English practice call, identify a supported symptom, suggest a useful next question during the conversation, and save a ticket. The laptop handles speech and guidance locally. The technician decides what to ask, what to try and what to save.

## Project cost requirement

Use only free tools and APIs in every phase. If a future external API has a free quota, the integration must stop making requests at that limit to prevent charges.

## Implementation phases

| Phase | What to build | What to test |
| --- | --- | --- |
| 1. Local workstation | Start the Python server from the Windows launcher. Open the React workspace in the technician’s browser. | The call screen opens, the microphone is off and a fresh database has an empty ticket history. |
| 2. Speech and recording | Send short chunks of microphone or sample audio to the bundled Vosk English model. Show interim words and completed phrases. Make a downloadable WAV available when recording is selected. | Try sample audio first. Then start the microphone, say the same complaint and pause. Confirm the words and stop capture. With recording enabled, download and listen to a WAV before starting a new call. |
| 3. Live troubleshooting | Match completed phrases to local articles. Track the caller’s answers and update the technician’s next question, suggested checks and matched terms. | For a laptop that cannot open websites, compare a phone on the same Wi-Fi. A working phone should lead to a browser check. A phone that also fails should lead to checking another site on both devices. |
| 4. Tickets and history | Save the transcript, a short summary, technician notes and status to SQLite. Reopen, resolve, delete and export tickets. | Save a practice call, open its history entry and mark it resolved. Restart the app and confirm the saved entry still appears. Export the CSV and inspect the row. |
| 5. Verification and handoff | Test the audio pipeline, decision rules, database and web API. Deliver the source, model, built interface and one Windows launcher together. | Run the automated suite. On the actual laptop, complete one practice call using your voice and check how the recognizer handles “can” and “cannot”. |

## Follow the implementation

- **Phase 1.** Start with `backend/app/main.py` for the local routes and `frontend/src/App.jsx` for the screen and user actions.
- **Phase 2.** Follow the audio session in `backend/app/audio/live.py`, then the recognition worker in `backend/app/transcription/recognize.py`. Live audio and the bundled sample use the same recognizer.
- **Phase 3.** Read `knowledge_base/networking/websites.json`. Its first question and two follow-up branches are visible in the app. The matching code lives in `backend/app/recommendation/`.
- **Phase 4.** Open `backend/app/tickets.py`. A call has one ID, so saving it again updates its ticket. Audio downloads are separate from the ticket transcript.
- **Phase 5.** Read `backend/tests/test_engine.py`, `test_tickets.py` and `test_app.py`. The tests use isolated practice data.

## Practice scenarios

| What the caller says | First check |
| --- | --- |
| “My laptop is connected to Wi-Fi, but websites will not open.” | Try the same website on another device connected to that Wi-Fi. |
| “My laptop cannot connect to Wi-Fi.” | Check whether the expected wireless network appears on the laptop. |
| “My printer is offline.” | Check the printer and its connection. |
| “My laptop has no sound.” | Determine whether another app can play sound. |
| “My second monitor is blank.” | Check the monitor’s power and display input. |

## Scope of this release

This is a single-technician workstation for 64-bit x86 Windows. It captures the default Windows microphone. For a practice call, speak the caller’s lines yourself. Capturing a remote caller inside Teams, Zoom or a headset requires a separate audio-routing integration. The speech model is US English. The guidance uses the five curated articles and their follow-up rules. The app asks for more detail when it cannot match a symptom.
