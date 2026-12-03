#!/usr/bin/env python3
"""Verificar SHA externo sin extraer ni descifrar; no demuestra recuperabilidad."""
import hashlib
import json
from pathlib import Path
import re
import sys

def sha(path):
    value=hashlib.sha256()
    with path.open('rb') as source:
        for block in iter(lambda:source.read(1048576), b''): value.update(block)
    return value.hexdigest()

def regular(path, root):
    if path.is_symlink() or not path.is_file(): raise ValueError('Se requiere archivo regular')
    path.resolve().relative_to(root)

def main():
    mode, value=sys.argv[1:]
    root=Path(value)
    if not root.is_absolute() or root.is_symlink(): raise ValueError('Ruta absoluta sin enlace requerida')
    count=0
    if mode=='file':
        regular(root,root.parent.resolve())
        sidecar=Path(str(root)+'.sha256'); regular(sidecar,root.parent.resolve())
        if sidecar.stat().st_size>4096: raise ValueError('Sidecar demasiado grande')
        expected=sidecar.read_text(encoding='utf-8').split()[0]
        if not re.fullmatch('[0-9a-fA-F]{64}',expected) or sha(root)!=expected.lower(): raise ValueError('SHA-256 incorrecto')
        count=1
    elif mode=='tree':
        root=root.resolve(strict=True)
        catalog=root/'SHA256SUMS'; regular(catalog,root)
        if catalog.stat().st_size>64*1024*1024: raise ValueError('Catálogo demasiado grande')
        seen=set()
        for line in catalog.read_text(encoding='utf-8').splitlines():
            checksum,name=line.split('  ',1)
            if not re.fullmatch('[0-9a-fA-F]{64}',checksum) or name in seen or not name or '\\' in name: raise ValueError('Catálogo inválido')
            relative=Path(name)
            if relative.is_absolute() or '..' in relative.parts: raise ValueError('Ruta fuera de raíz')
            target=root/relative; regular(target,root)
            if sha(target)!=checksum.lower(): raise ValueError('SHA-256 incorrecto')
            seen.add(name); count+=1
        if not count: raise ValueError('Catálogo vacío')
    else: raise ValueError('Modo no permitido')
    print(json.dumps({'verified_files':count,'verification':'external-sha256-only','restore_test':'not-tested'}))
if __name__=='__main__': main()
