# DILAS artwork

The app's pictures are made from one master set by `python scripts/make_icon.py`:

| File | Where it is used |
|---|---|
| `drdila.png` | window and taskbar icon |
| `drdila.ico` | Windows app, installer and shortcuts |
| `header.png` | the lockup in the app's top bar |
| `about.png` | the picture in About |
| `installer-small.bmp` | the installer's small picture, top right |
| `installer-side.bmp` | the installer's side panel |

The master pictures live in `artwork/`. A new logo set drops in there under the same
names, and `make_icon.py` cuts everything else from it, so nothing else in the app needs
changing. The pieces it reads are the app icon, the header with light lettering, the
installer side panel and the About picture; the rest of the set is kept for other uses.

The app icon (`drdila.png`, `drdila.ico`) is the mark on a white rounded tile. On a transparent
background its navy half disappeared on a dark wallpaper or taskbar. The sizes up to 32 px are
drawn with heavier strokes so the mark still reads.

The top bar wears the logo's navy, `NAVY` in `drdila/app/widgets.py`, which is the same
colour as the set's navy header, so the lockup sits on it without a seam. On that navy the
mark's dark half would disappear, so `make_icon.py` draws it in the set's pale colour, the
way the navy side panel does. The teal is never changed.

`09_DILAS_preview.png` is the 1280 x 640 picture for the GitHub social preview and the
Zenodo record. It is set by hand in the repository settings; nothing in the code uses it.
