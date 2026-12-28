# Tropo for Windows: one Tropo.exe that repairs Windows from plain-language requests

**[Читать по-русски: README.md](README.md)** · English · [About Tropoklad OS](../../README.md)

Tropo for Windows is a free program in a single file, `Tropo.exe`, that finds common faults in Windows 10 and 11, suggests one step at a time, waits for a yes and can undo the last step. It is the Windows version of Tropo, the assistant from Tropoklad OS. Version 0.2.1.

**Know this first:**
- Tropo speaks Russian. It has only been tested on Russian Windows.
- The file has no paid developer signature, so Windows calls the publisher unknown.
- It runs on Windows 10 version 1903 or newer and on Windows 11. Nothing to install: .NET Framework 4.8 is already part of both.

## How to download and check Tropo.exe

1. Download `Tropo.exe` from the [tropo-windows-0.2.1 release](../../../../releases/tag/tropo-windows-0.2.1).
2. Open PowerShell in the folder with the file and run

   ```
   Get-FileHash .\Tropo.exe
   ```

   The `Hash` line has to match the SHA256 sum on the release page. Letter case does not matter. If it differs, do not run the file.
3. Double-click the file. If a blue SmartScreen window appears, choose "More info", then "Run anyway".

Windows asks for administrator rights only after you have said yes to a step that needs them. If you did not ask for a change, answer No.

To remove Tropo, close it and delete the file. Its journal and settings are in `%LOCALAPPDATA%\Tropo`.

## What can it do?

| Type this | Meaning | What happens |
|---|---|---|
| `проверь компьютер` | check my computer | looks at disk space, memory, startup programs, internet and sound. Changes nothing |
| `нет звука` | no sound | finds muted sound, volume near zero or a stopped audio service |
| `нет интернета` | no internet | finds a disabled adapter, a dead proxy, a DNS server entered by hand, or no address from the router |
| `мало места` | low disk space | shows what fills the disk. Deletes only temporary files older than a day |
| `поставь vlc` | install vlc | installs through winget and shows the exact package name before you agree |
| `покажи, где включается звук` | show me where to turn sound on | opens Windows settings and points at the volume with a green cursor |
| `отмени` | undo | reverts the last step. Deleted temporary files cannot be restored |
| `история` | history | lists the changes |
| `позови малыша` | call the character | puts Tropo in the lower right corner of the screen |
| `ключ` | key | connects an AI model |

The terminal also recognises some English words: `no sound`, `no internet`, `disk space`, `clean`, `check`, `install vlc`, `undo`, `help`, `exit`, and `yes` as consent. The answers are still in Russian.

The desktop character opens programs, folders and websites, changes the volume, controls the player, sets timers and switches desktops. It does these at once, without a question, and "undo" does not revert them. Such requests have to be in Russian.

## Which AI does it use, and where do my words go?

None at first. Ordinary phrases are handled by code. If Tropo does not understand a phrase, it asks for permission to send it through our server to a third-party AI model. Only the server is ours.

- Our server receives the phrase and a fingerprint that tells one computer from another. The computer name and the Windows ID are not sent. Only the phrase goes on to the model.
- Text that looks like a password or a key is cut out first. This works by pattern and can miss an unusual one, so do not type passwords.
- The model only picks an action from a list. Tropo still waits for your yes before it changes Windows.
- The limit is about 45 such phrases a day. If you refuse once, Tropo does not ask again.

You can connect your own model instead: any service with an `https://…/v1` address, or Ollama on the same computer at `http://127.0.0.1:11434/v1`. The key is encrypted with Windows DPAPI. Your own model is required for conversation and for working with the mouse. What a cloud service then sees:

- **In conversation:** your words, the earlier conversation, notes about you, recent tasks, the time and the computer's load.
- **When it works with the mouse,** after your yes: the names of open programs, then a picture of the window it works in and the list of buttons and fields there. If it finds a password field in that window, it takes no picture and does not read the field.
- **From the terminal:** only the phrase Tropo did not understand.

Text that looks like a password or a key is cut out here too, by the same patterns. Nothing is cut out of the picture itself, so close anything private in that window first. With a local Ollama all of this stays on the computer.

## Can it control the mouse?

Yes, with your own AI model and after a yes each time. It sees the names of open programs, and after that the list of controls and a picture of the one window it works in. Touch the mouse or a key and it stops at once.

It does not press buttons for payment, sending, publishing, deleting, installing, signing in or giving consent: it recognises them by their labels and tells you what to press. It does not open terminals, the registry editor, the task manager, password managers, remote access programs or windows with administrator rights. One task is limited to 30 steps, 80 presses and 8 minutes.

We tested this with `qwen3.5:9b` in Ollama. It manages simple tasks but sometimes gets confused and gives up. Start Ollama with `OLLAMA_CONTEXT_LENGTH=32768`.

## What it cannot do

It does not install drivers, switch the sound output device, repair cables, routers or the provider's network, or remove programs it did not install. There is no voice input on Windows.

## What has been tested?

| Where | What |
|---|---|
| Windows 10, Russian, virtual machine | version 0.1.0: everything it could do then, and undo of every step that can be undone. A build before 0.2.0: AI without a key, the desktop character, sound repair and undo |
| Windows 11 Pro 25H2, Russian, ordinary computer | version 0.1.0: sound, internet, disk space. The system was healthy, so there was nothing to repair |
| Windows 11 Home 25H2, Russian, ordinary computer | builds before 0.2.0: mouse control with `qwen3.5:9b`, computer check, volume, reminders, deleting temporary files |

Not tested: installing programs and repairs on Windows 11, the AI without a key in the Tropo window on Windows 11, Windows in any language other than Russian, mouse work on websites, stopping the mouse with a real hand, the media player, switching desktops, two monitors, display scaling above 125%, Windows on ARM, stronger AI models.

## How is it built?

Only [`Engine.cs`](Engine.cs) changes the system. The order is always the same: question, a journal entry with the previous state, action, check of the result, a "done" entry. Phrases are parsed in [`Words.cs`](Words.cs), the connection to our server is in [`Gate.cs`](Gate.cs), and the mouse rules are in [`malysh/Rules.cs`](malysh/Rules.cs).

To build it, run this in the `windows` folder:

```
dotnet build -c Release
terminal-tests\bin\Release\net48\TerminalTests.exe
terminal\bin\Release\net48\Tropo.exe
```

`Tropo.exe --version` prints the version. The license is [MIT](../../LICENSE).
