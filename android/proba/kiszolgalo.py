#!/usr/bin/env python3
"""Próba-kiszolgáló a futtató gépen: bármilyen útvonalra ugyanazt a rövid videót adja (az emulátor
a 10.0.2.2:8000 címen éri el), így a letöltés a YouTube-tól függetlenül kipróbálható.
Használat: kiszolgalo.py proba.mp4"""
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ADAT = open(sys.argv[1], "rb").read()


class K(BaseHTTPRequestHandler):
    def _fej(self):
        self.send_response(200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Content-Length", str(len(ADAT)))
        self.end_headers()

    def do_HEAD(self):
        self._fej()

    def do_GET(self):
        self._fej()
        self.wfile.write(ADAT)


ThreadingHTTPServer(("0.0.0.0", 8000), K).serve_forever()
