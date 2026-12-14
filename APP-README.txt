DESKTOP PET
===========

This folder has the pet. You do not need Python.

INSTALL IT
----------

1. Do not start the pet from inside the zip file. Unpack the zip first.
2. Double click Launcher.exe.
3. Press Install. The launcher:
   - puts the pet in a folder of its own,
   - downloads the voice files (about 1.4 GB) one time,
   - makes a shortcut on your desktop.
4. When the window says "The pet is ready", open Desktop Pet from your
   desktop.

The pet does not start by itself. That is on purpose.

Tick "Open the pet when Windows starts" in the launcher when you want it to
come up with Windows.

START IT LATER
--------------

Open Desktop Pet from the desktop, or the Start menu. The launcher also has a
Start button.

Say "Hey pixel" and then a command, for example "open Notepad".

Right click the pet for Settings. There you can pick your microphone and
connect an AI service.

WHERE THINGS ARE SAVED
----------------------

The program goes to:
  C:\Users\<your name>\AppData\Local\Programs\DesktopPet

The pet writes its files to:
  C:\Users\<your name>\DesktopPet

That folder holds:
  config.json       your settings and your API key
  models\           the voice files
  profiles\         your saved voice and the speech notes
  cache\            the spoken lines it already made
  logs\             a log when the pet has no console

If something goes wrong, read logs\pet.log.

THE VOICE DOES NOT WORK
-----------------------

The pet and its commands work without the voice. Only the ears need Python.

If you see "Failed to start embedded python interpreter", the Python install
on the PC is broken or is not an install. Open DesktopPet.exe with
--fix-python, or read the file "fix the voice.txt" in the folder above. It
says which page to open and what to press.

REMOVE IT
---------

Open Launcher.exe and press Remove. That deletes the shortcut, the program,
the voice files and your settings. Your own files stay.

UPDATES
-------

The pet looks for a newer version when it starts. When there is one, a small
window shows what changed. It also has the download link. The launcher has a
Check for updates button too.

Windows may show "Windows protected your PC" the first time, because the file
is new and has no signature. Click "More info", then "Run anyway".

The names Steam, Discord, Spotify and others belong to their owners. This pet
is a separate tool.
