from bot import Conversacion, MENU


def main() -> None:
    sesion = Conversacion()
    print("Prueba local de BRAVO. Los mensajes solo aparecen en esta ventana.")
    print("Escribe /nuevo para iniciar otra conversación o /salir para terminar.\n")
    print(MENU)
    while True:
        try:
            mensaje = input("\nCliente > ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if mensaje.casefold() == "/salir":
            break
        if mensaje.casefold() == "/nuevo":
            sesion = Conversacion()
            print(MENU)
            continue
        respuesta = sesion.responder(mensaje)
        print(f"BRAVO > {respuesta}" if respuesta else "[Bot en pausa por atención humana]")


if __name__ == "__main__":
    main()
