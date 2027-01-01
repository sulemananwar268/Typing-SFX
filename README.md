# Typing SFX

Typing SFX is an NVDA add-on that gives you clear, customizable audio feedback while you type. Each keystroke has its own sound, and you can use a different sound profile for each application.

- **Author:** [Suleman Anwar](https://github.com/sulemananwar268)
- **Download:** [Latest release](https://github.com/sulemananwar268/Typing-SFX/releases/latest)
- **Compatibility:** NVDA 2019.3 and later, last tested with 2026.3.3
- **License:** [GNU GPL v3](LICENSE)

## Features

- **Real-time typing sounds:** Hear sounds for characters, spaces, backspaces and Enter, with 23 sound packs to choose from.
- **Whole word echo:** Speaks the entire word after you finish typing or editing it, instead of only the newly typed characters.
- **Number feedback:** Separate sounds for digits, with or without speech, in three voices.
- **Application-based sound profiles:** Create, edit, rename and delete profiles for individual applications.
- **Custom text in protected fields:** Choose the text or symbol announced in protected fields, such as "bullet" or "dot" instead of "star".
- **Password and secure field control:** Choose whether numbers are spoken, sounded, or both in protected fields.
- **Automatic updates:** Checks GitHub for a new version shortly after NVDA starts, and can download and install it for you.

## Installation

1. Download the `.nvda-addon` file from the [latest release](https://github.com/sulemananwar268/Typing-SFX/releases/latest).
2. Open the file and confirm that you want to install the add-on.
3. Restart NVDA when asked.

**Upgrading from version 2.3 or earlier:** Those versions can't update to 2.4 or later automatically, so install it with the steps above. The old version is removed for you, and your settings and profiles are kept.

## Settings

- **Main settings:** NVDA Menu > Preferences > Settings > Typing SFX. You can also turn off automatic update checks or check for an update here.
- **Application profiles:** NVDA Menu > Tools > Typing SFX Profiles.

## Keyboard shortcuts

| Shortcut | Action |
| --- | --- |
| NVDA+Shift+K | Turn typing sounds on or off |
| NVDA+Shift+N | Change the number sound mode: off, on, or on with speech |
| NVDA+Shift+O | Change the number sound mode for protected fields |
| NVDA+Shift+P | Turn speaking of passwords on or off |

These shortcuts change the profile of the application you are in, or the Default profile if it has none. NVDA+Shift+O works only while number sounds are on.

You can change these in NVDA Menu > Preferences > Input gestures, under Typing SFX. You can also assign shortcuts there to open Typing SFX Profiles and to check for updates, which have none by default.

## What's new

See the [releases page](https://github.com/sulemananwar268/Typing-SFX/releases) for downloads of every version.

- **2.5:** Added the Infinix_New typing sound pack. Typing SFX Profiles no longer has a default shortcut (it was NVDA+Shift+C).
- **2.4:** Renamed the add-on internally to TypingSFX for the NVDA Add-on Store. The add-on's help now opens from NVDA.
- **2.3:** Made typing sounds play without slowing NVDA down (faster playback needs NVDA 2025.1 or later). Update checks keep working when GitHub's hourly limit is reached.
- **2.2:** Added automatic updates.
- **2.1:** Added custom protected field text. Fixed bugs when typing numbers and when typing in Windows Terminal.
- **2.0:** Added application-based sound profiles and whole word echo.
- **1.3:** Added compatibility with NVDA 2026.1.
- **1.2:** Added compatibility with NVDA 2025.3.3.
- **1.1:** Fixed several bugs.
- **1.0:** Initial release.

## Credits

Inspired by [Typing Settings](https://github.com/abdallah-haider/typing_settings) by Abdallah Hader.

For feedback and suggestions, [contact us](mailto:suleman@arslananwar.com).
