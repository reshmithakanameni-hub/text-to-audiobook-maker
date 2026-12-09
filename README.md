# Text to Audiobook Maker

A Python web app that turns pasted text or PDF and TXT files into chapter audio that users can play or download.

## Features

- Paste text or upload a PDF or TXT file.
- Clean long text and split it into chapters.
- Choose English, Hindi, Telugu, Tamil, French, Spanish, German, or Japanese.
- Choose normal or slow speech.
- Play each chapter and download its MP3, or download all chapters in a ZIP file.
- View recent conversion details in the app's History page.
- Use the About page for app information.

English-to-English audio skips translation. Other language pairs use online translation services (Google first, MyMemory as a backup). These services need internet and their free access can sometimes be unavailable or limited. gTTS also needs internet to create speech. Scanned PDFs need OCR before text can be extracted.

## Requirements

- Python installed on your computer.
- Internet connection to install packages and create speech or translate text.

## Run on Windows

Open PowerShell in this folder and run:

```powershell
py -m pip install -r requirements.txt
py app.py
```

Then open this address in your browser:

```text
http://127.0.0.1:8080
```

Keep the PowerShell window open while using the app. Press `Ctrl+C` in that window to stop it.

## Project files

```text
app.py             App source code
requirements.txt   Python package list
README.md          Project and run instructions
.gitignore         Files to leave out of GitHub
```

The app stores conversion details locally in `history.json`. That file is ignored by Git because it contains a record of app use. Do not upload private text or personal information.
