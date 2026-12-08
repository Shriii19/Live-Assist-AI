# Live Assist AI

A local, single-technician Windows workstation. Follow a live transcript, ask the next troubleshooting question, then save a support ticket. The English speech model and the browser interface are included. The app runs on the existing 64-bit Python installation without an API key or package install.

## Project cost requirement

Use only free tools and APIs for current and future features. The dashboard uses a local API on the laptop, and Vosk handles speech recognition offline.

## Run your first call

1. Double-click **Start Live Assist AI.cmd**. Leave the console window open while you work. It opens a browser tab and prints a local link you can use if the tab does not open.
2. Try the **sample audio** in the call workspace. The recorded caller says their laptop is connected to Wi-Fi but websites will not open. Look for **“Can another device on the same Wi-Fi open websites?”**
3. Start the microphone. When the status shows **Listening**, say **“My phone can open websites on the same Wi-Fi.”** Pause. The next question should ask about trying another browser on the laptop. A typed caller reply follows the same troubleshooting rules.
4. Stop the microphone. Save the ticket with a short note, then open **Ticket history**. You can change its status, export the history to CSV or delete a practice ticket.
5. Start a new call to clear the workspace. Press **Ctrl+C** in the launcher console when you want to shut down the app.

## Where your work goes

- **Current call.** The transcript stays in server memory until you start a new call or stop the app. Refreshing the browser reconnects to that call.
- **Audio.** Recording is off by default. With the speaker’s agreement, enable recording before starting a segment, then download its WAV before clearing the call or stopping the server. A downloaded file remains wherever your browser saved it.
- **Saved tickets.** The app creates `data/tickets.sqlite3` in the project folder on first launch. Tickets keep the transcript, guidance and notes. Anyone with filesystem access to that database can read it.
- **Online references.** Speech, suggestions and saved tickets work offline. Opening an official support link or searching Microsoft Learn uses your browser’s internet connection.

## If the microphone is quiet

Select your microphone in Windows **Settings → System → Sound → Input** and speak while watching its input meter. Under **Privacy & security → Microphone**, enable microphone access for desktop apps. On Windows 10 use **Privacy → Microphone**. Restart microphone capture after changing the input. Try the bundled sample to test speech recognition independently of the microphone.

## Run from source

From the project folder, run the following commands in PowerShell. The first command starts the application. Stop it with Ctrl+C before using the same console to run the tests.

```powershell
python -B backend/app/main.py
python -B -m unittest discover -s backend/tests -v
```

If you edit the React source, run `npm install` and `npm run build` inside `frontend`, then refresh the browser. The prebuilt app works without Node. The native speech libraries target x86-64 Windows. Python 3.10 or newer is required.

The [phase plan and practice scenarios](documentation/requirements.md) explain what each part does and how to test it. Speech model and native library notices are in `backend/app/transcription/runtime/`. The React and scheduler licenses are in `frontend/licenses/`.
