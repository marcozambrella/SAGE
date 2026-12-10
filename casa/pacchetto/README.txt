SAGE Home
=========

SAGE Home runs on a computer in the house, which stays on. It reads the cameras (or a phone used as a camera),
recognises falls, exits, drinks, medications, meals and nights, and sends only the events to the SAGE web app.
The video never leaves the house.

How to start
1. On the Cameras page of the web app, download sage.env (your home's key). You can leave it in your Downloads
   folder: SAGE Home finds it there.
2. Double-click "Start SAGE Home".
   The first time it downloads what it needs (about 1 GB, 5 to 20 minutes). Then a page opens in the browser:
   connect each camera, draw its zones and press Save. SAGE Home then starts by itself.
3. Leave the window open and the computer on.
   From then on, Start SAGE Home also opens the SAGE web app in the browser. SAGE Home also starts by itself when
   the computer is switched on, and puts a "SAGE Home" icon on the desktop (Windows and Mac).

To change the cameras later, double-click "Connect cameras" (it also starts SAGE Home if it is off): SAGE Home uses
the changes right away.

The first time, the computer may ask whether you trust the file:
- Windows: click More info, then Run anyway.
- Mac: open System Settings, Privacy & Security, and click Open Anyway.
- Linux: right-click the file and choose Allow Launching (or confirm Launch anyway).

Step-by-step guide, and what every message means: https://marcozambrella.github.io/SAGE/download.html
To remove SAGE Home, close its window and delete this folder, the "SAGE Home" icon on the desktop and the file that
starts it with the computer:
- Windows: press Win+R, type shell:startup and delete "SAGE Home.bat".
- Mac: in your home folder, Library, LaunchAgents, delete com.sage.home.plist.
- Linux: delete ~/.config/autostart/sage-home.desktop.

Keep sage.env private: it is your home's key. If you lose it, download a new one from the web app.

SAGE is a hackathon prototype, not a medical device. Non-commercial use only (see LICENSE): some of the models were
trained on datasets that allow only non-commercial use, and Ultralytics YOLO is licensed under AGPL-3.0.
