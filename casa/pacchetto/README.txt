SAGE Home
=========

SAGE Home runs on a computer in the house, which stays on. It reads the cameras (or a phone used as a camera),
recognises falls, exits, drinks, medications, meals and nights, and sends only the events to the SAGE web app.
The video never leaves the house.

Step-by-step guide: https://marcozambrella.github.io/SAGE/download.html

In short:
1. Install uv: https://docs.astral.sh/uv/getting-started/installation/
2. From the Cameras page of the web app, download sage.env into this folder.
3. Connect the cameras: a page opens in the browser, where you find each camera, see it live and draw its zones.
   Windows: double-click collega.bat    Linux and macOS: ./collega.sh
   The first time it downloads the libraries (about 1 GB) and takes a few minutes.
4. Start SAGE Home and leave it running:
   Windows: double-click avvia.bat      Linux and macOS: ./avvia.sh

Keep sage.env private: it is your home's key. If you lose it, download a new one from the web app.

SAGE is a hackathon prototype, not a medical device. Non-commercial use only (see LICENSE): some of the models were
trained on datasets that allow only non-commercial use, and Ultralytics YOLO is licensed under AGPL-3.0.
