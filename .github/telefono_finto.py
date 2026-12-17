"""Finto telefono con IP Webcam per la prova degli zip: video MJPEG su /video, un video pubblico in loop a 10 fotogrammi
al secondo, come una telecamera vera. Uso:  python telefono_finto.py video.mp4"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import sys
import time

import cv2

VIDEO = sys.argv[1]
PORTA = 8090
FPS = 10


class Telefono(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def do_GET(self):
        if self.path == "/":
            corpo = b"<html><head><title>IP Webcam</title></head><body>IP Webcam</body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)
            return
        if self.path != "/video":
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=fotogramma")
        self.end_headers()
        cattura = cv2.VideoCapture(VIDEO)
        try:
            while True:
                riuscito, immagine = cattura.read()
                if not riuscito:
                    cattura.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    continue
                _, jpeg = cv2.imencode(".jpg", immagine)
                dati = jpeg.tobytes()
                self.wfile.write(b"--fotogramma\r\n")
                self.wfile.write(b"Content-Type: image/jpeg\r\n")
                self.wfile.write(b"Content-Length: " + str(len(dati)).encode() + b"\r\n\r\n")
                self.wfile.write(dati)
                self.wfile.write(b"\r\n")
                time.sleep(1 / FPS)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return
        finally:
            cattura.release()


ThreadingHTTPServer(("127.0.0.1", PORTA), Telefono).serve_forever()
