"""Ponto de entrada do Estúdio Visual do Promos do Corvo."""

from __future__ import annotations

import argparse

from src.studio_server import start_studio_server


def main() -> None:
    parser = argparse.ArgumentParser(description="Abre o painel visual local do Promos do Corvo.")
    parser.add_argument("--port", type=int, default=8765, help="Porta local (padrão: 8765).")
    parser.add_argument("--no-browser", action="store_true", help="Não abre o navegador automaticamente.")
    args = parser.parse_args()
    start_studio_server(port=args.port, open_browser=not args.no_browser)


if __name__ == "__main__":
    main()
