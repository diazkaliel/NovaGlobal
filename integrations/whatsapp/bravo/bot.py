"""Conversación de BRAVO. Cada cliente debe tener su propia sesión."""

from dataclasses import dataclass
from typing import Literal


MENU = (
    "¡Hola! Gracias por escribir a Personalizaciones BRAVO.\n"
    "1. Cotizar un pedido personalizado\n"
    "2. Ver el catálogo\n"
    "3. Hablar con una persona"
)


@dataclass
class Conversacion:
    etapa: Literal["menu", "producto", "cantidad", "fecha", "persona"] = "menu"
    producto: str = ""
    cantidad: int = 0
    fecha: str = ""

    def responder(self, mensaje: str, enlace_catalogo: str = "") -> str | None:
        texto = mensaje.strip()
        opcion = texto.casefold()
        if self.etapa == "persona":
            return None
        if opcion in {"persona", "hablar con una persona"} or (
            self.etapa == "menu" and opcion == "3"
        ):
            self.etapa = "persona"
            return "Dejo la conversación en manos del equipo de BRAVO."
        if opcion in {"menú", "menu", "cancelar"}:
            self.etapa = "menu"
            self.producto, self.cantidad, self.fecha = "", 0, ""
            return MENU
        if self.etapa == "producto":
            if not texto:
                return "¿Qué producto te gustaría personalizar?"
            self.producto = texto
            self.etapa = "cantidad"
            return "¿Cuántas unidades necesitas?"
        if self.etapa == "cantidad":
            if not (texto.isascii() and texto.isdecimal() and len(texto) <= 9 and int(texto) > 0):
                return "Escribe la cantidad en números, por ejemplo 3."
            self.cantidad = int(texto)
            self.etapa = "fecha"
            return "¿Para cuándo lo necesitas? Si aún no lo sabes, escribe «por definir»."
        if self.etapa == "fecha":
            if not texto:
                return "Escribe la fecha que tienes en mente o «por definir»."
            self.fecha = texto
            self.etapa = "persona"
            return (
                f"Tu solicitud de cotización\nProducto: {self.producto}\n"
                f"Unidades: {self.cantidad}\nFecha: {self.fecha}\n"
                "El equipo de BRAVO debe confirmar el precio y la disponibilidad."
            )
        if opcion in {"1", "cotizar"}:
            self.etapa = "producto"
            return "¿Qué producto te gustaría personalizar?"
        if opcion in {"2", "catálogo", "catalogo"}:
            if enlace_catalogo:
                return f"Puedes revisar el catálogo de BRAVO aquí: {enlace_catalogo}"
            return "Algunos ejemplos son poleras, tazones y jockeys. Escribe 1 para cotizar."
        return MENU
