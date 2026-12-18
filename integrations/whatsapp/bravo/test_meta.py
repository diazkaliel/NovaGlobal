import hashlib
import hmac
import http.client
import io
import json
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import meta


class PruebaWebhook(unittest.TestCase):
    def test_conversacion_por_http(self):
        config = meta.Config("100", "200", "v1.0", "token-ficticio", "secreto", "prueba")
        with tempfile.TemporaryDirectory() as tmp:
            ruta = Path(tmp) / "prueba.sqlite3"
            meta.inicializar(ruta)
            with meta.ThreadingHTTPServer(("127.0.0.1", 0), meta.manejador(ruta, config)) as servidor:
                hilo = threading.Thread(target=servidor.serve_forever)
                hilo.start()
                try:
                    def solicitar(metodo, camino, cuerpo=None, headers=None):
                        with closing(http.client.HTTPConnection(*servidor.server_address, timeout=4)) as canal:
                            canal.request(metodo, camino, cuerpo, headers or {})
                            respuesta = canal.getresponse()
                            return respuesta.status, respuesta.read()

                    camino = "/whatsapp/bravo"
                    consulta = "?hub.mode=subscribe&hub.challenge=123&hub.verify_token="
                    self.assertEqual(solicitar("GET", camino + consulta + "prueba"), (200, b"123"))
                    self.assertEqual(solicitar("GET", camino + consulta + "otro")[0], 403)

                    def escribir(texto, identificador, cliente="555", numero="200", firma_valida=True):
                        valor = {"metadata": {"phone_number_id": numero}, "messages": [{
                            "id": identificador, "from": cliente, "type": "text", "text": {"body": texto},
                        }]}
                        cuerpo = json.dumps({"object": "whatsapp_business_account", "entry": [{
                            "id": "100", "changes": [{"field": "messages", "value": valor}],
                        }]}).encode()
                        firma = hmac.new(b"secreto", cuerpo, hashlib.sha256).hexdigest()
                        headers = {"X-Hub-Signature-256": "sha256=" + firma if firma_valida else "otra"}
                        return solicitar("POST", camino, cuerpo, headers)[0]

                    self.assertEqual(escribir("hola", "falso", firma_valida=False), 403)
                    self.assertEqual(escribir("hola", "otra-marca", numero="300"), 200)
                    for texto, identificador in [("1", "a"), ("1", "a"), ("Tazones", "b"),
                                                 ("3", "c"), ("viernes", "d"), ("hola", "e")]:
                        self.assertEqual(escribir(texto, identificador), 200)
                    self.assertEqual(escribir("hola", "f", cliente="777"), 200)
                finally:
                    servidor.shutdown()
                    hilo.join()

            meta.inicializar(ruta)
            envios = []
            def transporte(config, cliente, respuesta):
                envios.append((cliente, respuesta))

            while meta.entregar_uno(ruta, config, transporte):
                pass
            self.assertEqual(len(envios), 5)
            self.assertIn("Unidades: 3", envios[3][1])
            self.assertEqual(envios[-1], ("777", meta.Conversacion().responder("hola")))
            with closing(sqlite3.connect(ruta)) as db:
                self.assertEqual(db.execute("SELECT estado FROM mensajes WHERE id='e'").fetchone(), ("pausado",))

    def test_peticion_a_graph(self):
        config = meta.Config("100", "200", "v1.0", "ficticio", "secreto", "prueba")
        with patch.object(meta, "urlopen", return_value=io.BytesIO(b'{"messages":[{"id":"wamid.1"}]}')) as abrir:
            meta.enviar(config, "555", "Hola")
        peticion = abrir.call_args.args[0]
        self.assertEqual(peticion.full_url, "https://graph.facebook.com/v1.0/200/messages")
        self.assertEqual(json.loads(peticion.data)["to"], "555")
        self.assertEqual(peticion.get_header("Authorization"), "Bearer ficticio")
