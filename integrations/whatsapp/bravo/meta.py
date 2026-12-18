"""Conector local para el número de prueba de WhatsApp Cloud API."""

import hashlib
import hmac
import json
import os
import re
import sqlite3
import threading
import time
from contextlib import closing
from dataclasses import asdict, dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request, urlopen

from bot import Conversacion


@dataclass(frozen=True)
class Config:
    waba: str
    numero: str
    version: str
    token: str
    secreto: str
    verificacion: str
    catalogo: str = ""

    @classmethod
    def cargar(cls):
        nombres = ("WABA_ID", "PHONE_NUMBER_ID", "GRAPH_VERSION", "ACCESS_TOKEN",
                   "APP_SECRET", "VERIFY_TOKEN")
        valores = []
        for nombre in nombres:
            valor = os.getenv("BRAVO_" + nombre, "").strip()
            if not valor:
                raise SystemExit(f"Falta configurar BRAVO_{nombre}.")
            valores.append(valor)
        config = cls(*valores, catalogo=os.getenv("BRAVO_CATALOGO_URL", ""))
        if not (re.fullmatch(r"[0-9]+", config.waba) and re.fullmatch(r"[0-9]+", config.numero)
                and re.fullmatch(r"v[0-9]+\.[0-9]+", config.version)):
            raise SystemExit("Revisa los identificadores y la versión de Graph API.")
        return config


def inicializar(ruta):
    with closing(sqlite3.connect(ruta)) as db, db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS sesiones (cliente TEXT PRIMARY KEY, estado TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS mensajes (
                id TEXT PRIMARY KEY, cliente TEXT NOT NULL, respuesta TEXT,
                estado TEXT NOT NULL, intentos INTEGER DEFAULT 0, disponible REAL DEFAULT 0
            );
        """)
        db.execute("UPDATE mensajes SET estado='incierto' WHERE estado='enviando'")


def recibir(ruta, config, evento):
    if evento.get("object") != "whatsapp_business_account":
        return
    with closing(sqlite3.connect(ruta)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        for entrada in evento.get("entry", []):
            if entrada.get("id") != config.waba:
                continue
            for cambio in entrada.get("changes", []):
                valor = cambio.get("value", {})
                numero = valor.get("metadata", {}).get("phone_number_id")
                if cambio.get("field") != "messages" or numero != config.numero:
                    continue
                for mensaje in valor.get("messages", []):
                    if mensaje.get("type") != "text":
                        continue
                    cliente, identificador = mensaje["from"], mensaje["id"]
                    nuevo = db.execute(
                        "INSERT OR IGNORE INTO mensajes(id, cliente, estado) VALUES (?, ?, 'recibido')",
                        (identificador, cliente),
                    )
                    if not nuevo.rowcount:
                        continue
                    fila = db.execute("SELECT estado FROM sesiones WHERE cliente=?", (cliente,)).fetchone()
                    sesion = Conversacion(**json.loads(fila[0])) if fila else Conversacion()
                    respuesta = sesion.responder(mensaje["text"]["body"], config.catalogo)
                    db.execute("INSERT OR REPLACE INTO sesiones VALUES (?, ?)",
                               (cliente, json.dumps(asdict(sesion))))
                    db.execute("UPDATE mensajes SET respuesta=?, estado=? WHERE id=?",
                               (respuesta, "pendiente" if respuesta else "pausado", identificador))


def enviar(config, cliente, respuesta):
    datos = {"messaging_product": "whatsapp", "to": cliente, "type": "text",
             "text": {"body": respuesta}}
    peticion = Request(
        f"https://graph.facebook.com/{config.version}/{config.numero}/messages",
        data=json.dumps(datos).encode(),
        headers={"Authorization": f"Bearer {config.token}", "Content-Type": "application/json"},
    )
    with urlopen(peticion, timeout=12) as respuesta_meta:
        if not json.load(respuesta_meta)["messages"][0]["id"]:
            raise ValueError("Falta la confirmación del envío")


def entregar_uno(ruta, config, transporte=enviar):
    with closing(sqlite3.connect(ruta)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        fila = db.execute("""
            SELECT id, cliente, respuesta, intentos FROM mensajes AS m
            WHERE estado='pendiente' AND disponible<=? AND NOT EXISTS (
                SELECT 1 FROM mensajes AS anterior WHERE anterior.cliente=m.cliente
                AND anterior.rowid<m.rowid AND anterior.estado IN ('pendiente','enviando')
            ) ORDER BY rowid LIMIT 1
        """, (time.time(),)).fetchone()
        if not fila:
            return False
        identificador, cliente, respuesta, intentos = fila
        db.execute("UPDATE mensajes SET estado='enviando', intentos=intentos+1 WHERE id=?", (identificador,))
    estado, espera = "aceptado", 0
    try:
        transporte(config, cliente, respuesta)
    except HTTPError as error:
        estado = "pendiente" if error.code == 429 and intentos < 5 else "rechazado"
        if error.code >= 500:
            estado = "incierto"
        espera = 5 * 2 ** intentos
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        estado = "incierto"
    if estado != "aceptado":
        print(f"Envío {estado}. Revisa la bandeja local.", flush=True)
    with closing(sqlite3.connect(ruta)) as db, db:
        db.execute("UPDATE mensajes SET estado=?, disponible=? WHERE id=?",
                   (estado, time.time() + espera, identificador))
    return True


def manejador(ruta, config):
    class Webhook(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass  # La URL de verificación contiene un secreto.

        def do_GET(self):
            url = urlsplit(self.path)
            if url.path != "/whatsapp/bravo":
                return self.send_error(404)
            params = parse_qs(url.query)
            token = params.get("hub.verify_token", [""])[0].encode()
            reto = params.get("hub.challenge", [""])[0]
            if (params.get("hub.mode") != ["subscribe"] or not reto
                    or not hmac.compare_digest(token, config.verificacion.encode())):
                return self.send_error(403)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(reto.encode())

        def do_POST(self):
            if urlsplit(self.path).path != "/whatsapp/bravo":
                return self.send_error(404)
            try:
                tamano = int(self.headers.get("Content-Length", ""))
            except ValueError:
                return self.send_error(400)
            if not 0 < tamano <= 1048576:
                return self.send_error(413)
            cuerpo = self.rfile.read(tamano)
            firma = "sha256=" + hmac.new(config.secreto.encode(), cuerpo, hashlib.sha256).hexdigest()
            if not hmac.compare_digest(firma.encode(), self.headers.get("X-Hub-Signature-256", "").encode()):
                return self.send_error(403)
            try:
                recibir(ruta, config, json.loads(cuerpo))
            except (ValueError, KeyError, TypeError, AttributeError):
                return self.send_error(400)
            except sqlite3.Error:
                return self.send_error(503)
            self.send_response(200)
            self.end_headers()
    return Webhook


def main():
    config = Config.cargar()
    ruta = Path(os.environ["LOCALAPPDATA"]) / "BravoWhatsAppPrueba" / "bot.sqlite3"
    ruta.parent.mkdir(exist_ok=True)
    with ThreadingHTTPServer(("127.0.0.1", 8181), manejador(ruta, config)) as servidor:
        inicializar(ruta)
        parar = threading.Event()

        def trabajador():
            while not parar.is_set():
                try:
                    if entregar_uno(ruta, config):
                        continue
                except sqlite3.Error:
                    print("Bandeja local no disponible.", flush=True)
                parar.wait(0.5)

        hilo = threading.Thread(target=trabajador)
        hilo.start()
        print("BRAVO escucha en http://127.0.0.1:8181/whatsapp/bravo")
        try:
            servidor.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            parar.set()
            hilo.join()


if __name__ == "__main__":
    main()
