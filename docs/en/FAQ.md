# Tropoklad OS and Tropo: frequently asked questions

[README](../../README.md) · [How it works](HOW.md) · [По-русски](../../README.ru.md)

## What is Tropoklad OS?

Tropoklad OS is a free Linux distribution based on Arch Linux with a built-in assistant, Tropo, that repairs the system and installs software from plain-language requests and takes a snapshot before every change. It uses btrfs and snapper for snapshots and KDE Plasma as an optional desktop. The current version is 0.1 and has only been tested in a virtual machine.

## Can an AI assistant fix Linux without breaking it?

No assistant can promise that, so Tropoklad OS is built to make a bad change reversible. Tropo takes a snapshot, makes one change, waits 5 seconds and checks failed services, network, DNS, package dependencies and free space. If something got worse, it puts the files back by itself. The AI model has no shell of its own: it picks from 18 listed actions, and code checks them. It may propose a shell command, but the command runs only after you have seen it and agreed.

## How do I undo a change made by an AI agent on Linux?

On Tropoklad OS, run `sudo tropo undo`. It restores the files changed by the last action, without a reboot. `sudo tropo undo 12` undoes change number 12, and `tropo changes` lists the numbers. On another Linux system you need a snapshot taken before the agent started. With snapper on btrfs, `snapper -c root undochange 41..42` restores the files that changed between snapshots 41 and 42, which is the command Tropo uses too.

## What if Linux does not boot after a change?

Pick "Tropoklad OS snapshots" in the boot menu, enter any snapshot and run `sudo tropo rollback` with its number, then reboot. The kernel is part of the snapshot, so the kernel and its modules always match. The broken system stays on the disk under the name `@old-date`. If the power goes out during a system update, the computer boots into the snapshot and restores itself.

## Does it work offline?

Partly. Fault detection, restarting and enabling services, undo, voice input and a downloaded local model work without internet. Installing programs and updates needs a connection, and so does the installer, which downloads about 2 GB.

## Which local LLM does it use on 8 GB RAM?

With 8 GB of RAM and no large graphics card, Tropo picks `qwen3.5:2b`, a 2.7 GB download that takes about 4 GB of memory while working. With 4 GB of RAM it picks `qwen3.5:0.8b`, which may only answer questions. With 12 GB or more it picks `qwen3.5:4b`. A graphics card with 8 GB gets `qwen3.5:9b`, and one with 24 GB gets `qwen3.8:27b`. All of them run in Ollama. Repair with the 2b and larger models has not been tested yet. The table is in [models.toml](../../src/share/models.toml).

## Do I need an API key or a graphics card?

No. Sound, printing, network, installing programs and undo work without any AI model. A local model runs on the processor if there is no suitable graphics card, only more slowly. A key is useful for unusual faults. Tropo accepts keys of any OpenAI-compatible service, and Codex can be connected with your own key.

## Does Tropo send my data to the cloud?

Not unless you connect a cloud service. With a local model, your requests and system logs stay on the computer. If you add a key, that service receives your request and the logs and config files the agent reads. Voice is recognised on the computer, and the text is then handled like a typed request. `tropo report` writes a file, removes the personal data it recognises and does not send it. On Windows, `Tropo.exe` asks for permission before it sends a phrase it did not understand through our server to a third-party AI model. The network connections of Tropoklad OS are listed in [How it works](HOW.md#what-goes-over-the-network-and-when).

## Is it a fork of Arch?

No. It is regular Arch Linux from the official repositories plus our own package `tropoklad` and a speech model package, `tropoklad-voice`. The rest of the system is updated with `sudo pacman -Syu`. The project is not affiliated with or endorsed by Arch Linux.

## Does Tropoklad OS support English?

Not really yet: the installer, the interface, the assistant's answers and voice input are in Russian. One English command works in the Tropo window and in the terminal: `install vlc`, with any program name. Other English requests are passed to the AI model, if one is connected, and it is told to answer in Russian. We have not tested that. Command names such as `tropo undo` are English.

## Can I install it next to Windows?

No. The installer takes one whole disk and erases everything on it, including Windows. If Windows is on a different disk, `tropo move` can copy your folders, browser bookmarks and Thunderbird mail from it. Before you erase that disk, check the list of skipped files: Tropo gives its name at the end of the transfer. Two things are not copied and are not on that list, so check them yourself: the rest of `AppData`, for example saved games, and folders outside your user profile, such as `C:\Photos`. Disk encryption is not available, and Secure Boot has to be turned off.

## Is it ready for a laptop or for daily use?

Not yet. Wi-Fi, sleep, battery and graphics cards have not been tested on real computers. Start with a virtual machine and keep a backup of important files.

## What are the system requirements?

An x86-64 processor, 4 GB of RAM and a 25 GB disk are the minimum. 16 GB of RAM and 60 GB of disk are comfortable. A graphics card is not required; one with 8 GB of memory helps the local AI model.

## Does Tropo work on Windows 10?

Yes. `Tropo.exe` runs on Windows 10 version 1903 or newer and on Windows 11, as a single file with nothing to install. It checks sound, internet and disk space, installs programs through winget and can undo its last step, except for deleted temporary files. It speaks Russian and has not been tested on a Windows in another language. It is a separate program from Tropoklad OS: see [Tropo for Windows](../../windows/terminal/README.en.md).

## Is Tropoklad OS free and open source?

Yes. Our code is under the [MIT license](../../LICENSE), so you can use, change and sell it, also in a closed project, if you keep the license text and the copyright line. Arch packages and AI models have their own licenses.
