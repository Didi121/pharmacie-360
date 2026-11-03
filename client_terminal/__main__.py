"""Point d'entrée du client terminal : python -m client_terminal"""
from __future__ import annotations

from .main import PharmacieApp


def main() -> None:
    PharmacieApp().run()


if __name__ == "__main__":
    main()
