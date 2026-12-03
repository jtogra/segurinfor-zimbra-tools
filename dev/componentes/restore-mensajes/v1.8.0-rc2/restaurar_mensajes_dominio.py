#!/usr/bin/env python3
"""Entrada por fases 1.7; conserva controles del motor y evita el asistente antiguo.

Uso: python3 restaurar_mensajes_dominio.py --help
No contiene un camino mutante alternativo a los gates de la CLI.
"""
from zimbra_mailbox_restore import main

if __name__ == "__main__":
    raise SystemExit(main())
