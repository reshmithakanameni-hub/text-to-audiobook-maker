from __future__ import annotations

import base64
import io
import json
import re
import zipfile
from datetime import datetime
from pathlib import Path

from gtts import gTTS
from nicegui import events, run, ui
from pypdf import PdfReader


LANGUAGES = {
    "English": "en",
    "Hindi": "hi",
    "Telugu": "te",
    "Tamil": "ta",
    "French": "fr",
    "Spanish": "es",
    "German": "de",
    "Japanese": "ja",
}

MYMEMORY_NAMES = {
    "English": "english",
    "Hindi": "hindi",
    "Telugu": "telugu",
    "Tamil": "tamil india",
    "French": "french",
    "Spanish": "spanish",
    "German": "german",
    "Japanese": "japanese",
}

HISTORY_FILE = Path(__file__).with_name("history.json")
MAX_TRANSLATION_CHARS = 4500


def clean_text(value: str) -> str:
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    value = re.sub(r"[ \t]+", " ", value)
    value = re.sub(r"\n{3,}", "\n\n", value)
    return value.strip()


def extract_file(name: str, data: bytes) -> str:
    if name.lower().endswith(".txt"):
        return data.decode("utf-8-sig", errors="replace")

    reader = PdfReader(io.BytesIO(data))
    return "\n\n".join(
        page.extract_text() or ""
        for page in reader.pages
    ).strip()


def split_chapters(text: str, limit: int = 3500) -> list[str]:
    sections = re.split(
        r"(?im)(?=^\s*(?:chapter|part|చాప్టర్|అధ్యాయం|அத்தியாயம்)\s+[^\n]+$)",
        text,
    )
    paragraphs = [
        part.strip()
        for section in sections
        for part in re.split(r"\n\s*\n", section)
        if part.strip()
    ]

    chapters = []
    current = ""

    for paragraph in paragraphs:
        while len(paragraph) > limit:
            if current:
                chapters.append(current)
                current = ""

            cut = paragraph.rfind(" ", 0, limit)
            if cut < limit // 2:
                cut = limit

            chapters.append(paragraph[:cut].strip())
            paragraph = paragraph[cut:].strip()

        if current and len(current) + len(paragraph) + 2 > limit:
            chapters.append(current)
            current = paragraph
        else:
            current = f"{current}\n\n{paragraph}".strip()

    if current:
        chapters.append(current)

    return chapters


def mymemory_chunks(text: str, max_bytes: int = 400) -> list[str]:
    chunks = []
    current_words = []
    current_size = 0

    for word in text.split():
        word_size = len(word.encode("utf-8"))

        if current_words and current_size + word_size + 1 > max_bytes:
            chunks.append(" ".join(current_words))
            current_words = []
            current_size = 0

        if word_size > max_bytes:
            piece = ""
            for character in word:
                if len((piece + character).encode("utf-8")) > max_bytes:
                    chunks.append(piece)
                    piece = ""
                piece += character

            if piece:
                current_words.append(piece)
                current_size = len(piece.encode("utf-8"))
        else:
            current_words.append(word)
            current_size += word_size
            if len(current_words) > 1:
                current_size += 1

    if current_words:
        chunks.append(" ".join(current_words))

    return chunks


def translate_text(
    text: str,
    source_language: str,
    target_language: str,
) -> tuple[str, bool]:
    if source_language == target_language:
        return text, False

    from deep_translator import GoogleTranslator, MyMemoryTranslator

    chunks = []
    remaining = text.strip()

    while remaining:
        if len(remaining) <= MAX_TRANSLATION_CHARS:
            chunks.append(remaining)
            break

        cut = remaining.rfind(" ", 0, MAX_TRANSLATION_CHARS)
        if cut < MAX_TRANSLATION_CHARS // 2:
            cut = MAX_TRANSLATION_CHARS

        chunks.append(remaining[:cut].strip())
        remaining = remaining[cut:].strip()

    try:
        translated = [
            GoogleTranslator(
                source=LANGUAGES[source_language],
                target=LANGUAGES[target_language],
            ).translate(chunk)
            for chunk in chunks
        ]

        if any(not part for part in translated):
            raise RuntimeError("The first translator returned empty text.")

        return " ".join(translated), False

    except Exception:
        try:
            backup = MyMemoryTranslator(
                source=MYMEMORY_NAMES[source_language],
                target=MYMEMORY_NAMES[target_language],
            )

            translated = [
                backup.translate(chunk)
                for chunk in mymemory_chunks(text)
            ]

            if any(not part for part in translated):
                raise RuntimeError("The backup translator returned empty text.")

            return " ".join(translated), True

        except Exception as error:
            raise RuntimeError(
                "Both translation services failed. Check your internet "
                "connection and the selected text language. Free services "
                "can be temporarily unavailable or rate limited."
            ) from error


def make_audio(text: str, language: str, slow: bool) -> bytes:
    buffer = io.BytesIO()
    gTTS(text=text, lang=LANGUAGES[language], slow=slow).write_to_fp(buffer)
    return buffer.getvalue()


def read_history() -> list[dict]:
    try:
        data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, json.JSONDecodeError):
        return []


def save_history(language: str, chapters: int, characters: int) -> None:
    history = read_history()
    history.insert(
        0,
        {
            "time": datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %Z"),
            "language": language,
            "chapters": chapters,
            "characters": characters,
        },
    )
    HISTORY_FILE.write_text(
        json.dumps(history[:30], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def create_one_chapter(
    chapter: str,
    source_language: str,
    target_language: str,
    slow: bool,
) -> tuple[bytes, str, bool]:
    spoken_text, used_backup = translate_text(
        chapter,
        source_language,
        target_language,
    )
    audio = make_audio(spoken_text, target_language, slow)
    return audio, spoken_text, used_backup


def refresh_history() -> None:
    history_container.clear()
    history = read_history()

    with history_container:
        if not history:
            ui.label("No conversions saved yet.").classes("text-slate-500")
            return

        for item in history:
            with ui.card().classes(
                "w-full rounded-xl border border-violet-100"
            ):
                ui.label(
                    f"{item.get('time', 'Unknown date')} · "
                    f"{item.get('language', 'Unknown')}"
                ).classes("font-semibold text-violet-900")
                ui.label(
                    f"{item.get('chapters', 0)} chapters · "
                    f"{item.get('characters', 0):,} characters"
                ).classes("text-sm text-slate-500")


ui.colors(
    primary="#6939b8",
    secondary="#d64b91",
    accent="#ff9165",
)
ui.page_title("Text to Audiobook Maker")
ui.add_head_html("""
<style>
body { background: #fff8f4; }
.app-shell { max-width: 1120px; margin: 0 auto; }
.hero {
    background: linear-gradient(115deg, #5428a5, #7841c2 48%, #db547f);
}
.soft-shadow { box-shadow: 0 16px 42px rgba(88,45,132,.12); }
</style>
""")


with ui.column().classes("app-shell w-full px-5 py-6 gap-5"):
    with ui.card().classes(
        "hero soft-shadow w-full rounded-3xl p-8 text-white"
    ):
        ui.label("✦ YOUR PERSONAL LISTENING STUDIO").classes(
            "text-amber-200 text-xs font-bold tracking-widest"
        )
        ui.label("Give your words a voice.").classes(
            "text-4xl font-extrabold tracking-tight"
        )
        ui.label(
            "Turn notes, stories, and documents into chapter audio "
            "you can play or download."
        ).classes("text-lg text-white/90")

        with ui.row().classes("gap-2 flex-wrap"):
            for badge in [
                "PDF & TXT",
                "8 languages",
                "Chapter playback",
                "ZIP download",
            ]:
                ui.label(badge).classes(
                    "rounded-full border border-white/40 "
                    "bg-white/15 px-4 py-2 text-sm font-semibold"
                )

    with ui.tabs().classes("w-full") as tabs:
        create_tab = ui.tab("Create audiobook", icon="auto_stories")
        history_tab = ui.tab("History", icon="history")
        about_tab = ui.tab("About", icon="info")

    with ui.tab_panels(tabs, value=create_tab).classes(
        "w-full bg-transparent"
    ):
        with ui.tab_panel(create_tab):
            with ui.card().classes(
                "soft-shadow w-full rounded-2xl p-6"
            ):
                ui.label("1. Add your text").classes(
                    "text-2xl font-bold text-slate-800"
                )
                ui.label(
                    "Upload a PDF/TXT or paste your text below. "
                    "Pasted text takes priority."
                ).classes("text-slate-500")

                text_box = ui.textarea(
                    placeholder="Paste a story, article, or class notes here…",
                    value="",
                ).props("outlined autogrow").classes("w-full")

                async def handle_upload(
                    event: events.UploadEventArguments,
                ) -> None:
                    try:
                        data = await event.file.read()
                        content = extract_file(event.file.name, data)

                        if not content:
                            ui.notify(
                                "No selectable text found. "
                                "Scanned PDFs need OCR.",
                                type="warning",
                            )
                            return

                        text_box.value = content
                        ui.notify(
                            f"Loaded text from {event.file.name}",
                            type="positive",
                        )
                    except Exception as error:
                        ui.notify(
                            f"Could not read file: {error}",
                            type="negative",
                        )

                ui.upload(
                    on_upload=handle_upload,
                    auto_upload=True,
                    max_file_size=20_000_000,
                ).props('accept=".pdf,.txt"').classes("w-full")

            with ui.card().classes(
                "soft-shadow w-full rounded-2xl p-6"
            ):
                ui.label("2. Choose audio settings").classes(
                    "text-2xl font-bold text-slate-800"
                )

                with ui.grid(columns=4).classes("w-full gap-4"):
                    source_select = ui.select(
                        list(LANGUAGES),
                        value="English",
                        label="Text language",
                    ).classes("w-full")

                    target_select = ui.select(
                        list(LANGUAGES),
                        value="Telugu",
                        label="Audio language",
                    ).classes("w-full")

                    speed_select = ui.select(
                        ["Normal", "Slow"],
                        value="Normal",
                        label="Speech speed",
                    ).classes("w-full")

                    character_label = ui.label("0 characters").classes(
                        "rounded-xl bg-orange-50 p-4 text-lg "
                        "font-semibold text-orange-800"
                    )

                text_box.on_value_change(
                    lambda event: character_label.set_text(
                        f"{len(event.value or ''):,} characters"
                    )
                )

                ui.label(
                    "Choose the language your text is written in "
                    "and the language you want to hear."
                ).classes("text-sm text-slate-500")

                ui.label(
                    "Non-English output needs an online translator. "
                    "Free services may be rate limited."
                ).classes("text-sm text-amber-800")

                status = ui.label("").classes("text-sm text-slate-600")
                progress = ui.linear_progress(value=0).classes("w-full")
                progress.visible = False
                results = ui.column().classes("w-full gap-4")

                async def generate() -> None:
                    text = clean_text(text_box.value or "")
                    if not text:
                        ui.notify(
                            "Paste text or upload a file first.",
                            type="warning",
                        )
                        return

                    source = source_select.value
                    target = target_select.value
                    chapters = split_chapters(text)

                    if not chapters:
                        ui.notify(
                            "No readable text was found.",
                            type="warning",
                        )
                        return

                    create_button.disable()
                    progress.visible = True
                    progress.value = 0
                    status.set_text(
                        f"Preparing {len(chapters)} chapter(s)…"
                    )
                    results.clear()

                    audio_chapters = []
                    spoken_chapters = []
                    fallback_used = False

                    try:
                        for index, chapter in enumerate(chapters, start=1):
                            status.set_text(
                                f"Processing chapter {index} "
                                f"of {len(chapters)}…"
                            )

                            audio, spoken_text, used_backup = await run.io_bound(
                                create_one_chapter,
                                chapter,
                                source,
                                target,
                                speed_select.value == "Slow",
                            )

                            audio_chapters.append(audio)
                            spoken_chapters.append(spoken_text)
                            fallback_used = fallback_used or used_backup
                            progress.value = index / len(chapters)

                        with results:
                            ui.label(
                                f"Audiobook ready — "
                                f"{len(audio_chapters)} chapter(s) in {target}."
                            ).classes(
                                "text-xl font-bold text-green-700"
                            )

                            if fallback_used:
                                ui.label(
                                    "Backup translator was used. "
                                    "Its free usage is limited."
                                ).classes("text-sm text-amber-800")

                            for index, (spoken_text, audio) in enumerate(
                                zip(spoken_chapters, audio_chapters),
                                start=1,
                            ):
                                with ui.card().classes(
                                    "w-full rounded-xl "
                                    "border border-violet-100"
                                ):
                                    ui.label(
                                        f"Chapter {index}"
                                    ).classes(
                                        "text-lg font-bold text-violet-900"
                                    )

                                    preview = spoken_text[:900]
                                    if len(spoken_text) > 900:
                                        preview += "…"

                                    ui.label(preview).classes(
                                        "text-slate-600"
                                    )

                                    audio_url = (
                                        "data:audio/mpeg;base64,"
                                        + base64.b64encode(audio).decode("ascii")
                                    )
                                    ui.audio(audio_url).classes("w-full")

                                    ui.button(
                                        f"Download chapter {index}",
                                        on_click=lambda data=audio, number=index:
                                            ui.download.content(
                                                data,
                                                f"chapter_{number}.mp3",
                                                "audio/mpeg",
                                            ),
                                        icon="download",
                                    ).props("outline")

                            zip_buffer = io.BytesIO()
                            with zipfile.ZipFile(
                                zip_buffer,
                                "w",
                                zipfile.ZIP_DEFLATED,
                            ) as archive:
                                for index, audio in enumerate(
                                    audio_chapters,
                                    start=1,
                                ):
                                    archive.writestr(
                                        f"chapter_{index}.mp3",
                                        audio,
                                    )

                            ui.button(
                                "Download all chapters as ZIP",
                                on_click=lambda data=zip_buffer.getvalue():
                                    ui.download.content(
                                        data,
                                        "audiobook_chapters.zip",
                                        "application/zip",
                                    ),
                                icon="folder_zip",
                            ).props("color=secondary")

                        save_history(
                            target,
                            len(audio_chapters),
                            len(text),
                        )
                        refresh_history()
                        status.set_text("Done!")
                        ui.notify(
                            "Audiobook created successfully.",
                            type="positive",
                        )

                    except Exception as error:
                        status.set_text("")
                        ui.notify(
                            str(error),
                            type="negative",
                            timeout=9000,
                        )
                    finally:
                        create_button.enable()
                        progress.visible = False

                create_button = ui.button(
                    "Create my audiobook",
                    on_click=generate,
                    icon="graphic_eq",
                ).props("color=primary unelevated").classes(
                    "w-full text-lg"
                )

        with ui.tab_panel(history_tab):
            with ui.card().classes(
                "soft-shadow w-full rounded-2xl p-6"
            ):
                ui.label("Conversion history").classes(
                    "text-2xl font-bold text-slate-800"
                )
                history_container = ui.column().classes(
                    "w-full gap-3"
                )

        with ui.tab_panel(about_tab):
            with ui.card().classes(
                "soft-shadow w-full rounded-2xl p-6"
            ):
                ui.label("About this app").classes(
                    "text-2xl font-bold text-slate-800"
                )
                ui.label(
                    "Create chapter audio from pasted text or selectable "
                    "text in PDF/TXT files. English-to-English skips "
                    "translation. Other language pairs try Google first "
                    "and MyMemory as a backup."
                ).classes("text-slate-600")
                ui.label(
                    "Scanned PDFs need OCR before their text can be extracted."
                ).classes("text-sm text-slate-500")


refresh_history()
ui.run(
    title="Text to Audiobook Maker",
    host="127.0.0.1",
    port=8080,
)