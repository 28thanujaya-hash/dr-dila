# DILAS artwork

The app's pictures are made from one master set by `python scripts/make_icon.py`:

| File | Where it is used |
|---|---|
| `drdila.png` | window and taskbar icon |
| `drdila.ico` | Windows app, installer and shortcuts |
| `header.png` | the lockup in the app's top bar |
| `installer-small.bmp` | the installer's small picture, top right |
| `about.png` | the picture in About (optional: About falls back to the header) |

The master pictures live in `artwork/`. A new logo set drops in there, and
`make_icon.py` cuts everything else from it, so nothing else in the app needs changing.
