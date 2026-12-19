"""Datos adicionales del ciudadano. La clave de cifrado depende de SECRET_KEY."""
import base64
import hmac
import json
import re
from cryptography.fernet import Fernet, InvalidToken
from flask import current_app
import db

def preparar(c):
    c.execute("""CREATE TABLE IF NOT EXISTS perfiles_ciudadanos(
        usuario_id INTEGER PRIMARY KEY REFERENCES usuarios(id) ON DELETE CASCADE,
        datos BLOB NOT NULL, actualizado TEXT NOT NULL)""")

def cifrador(uid):
    key=hmac.digest(current_app.secret_key.encode(),f"perfil-v1/{uid}".encode(),"sha256")
    return Fernet(base64.urlsafe_b64encode(key))

def texto(d,key,limit):
    v=d.get(key,"")
    if not isinstance(v,str) or len(v)>limit or re.search(r"[\x00-\x08\x0b-\x1f]",v):
        raise ValueError("Revisa el campo "+key+".")
    return v.strip()

def validar(d):
    nombre=" ".join(texto(d,"nombre",80).split())
    if len(nombre.split())<2 or not all(c.isalpha() or c in " '-.´’" for c in nombre):
        raise ValueError("Escribe nombres y apellidos.")
    tipo=texto(d,"tipo_doc",3)
    numero=texto(d,"dni",12).upper()
    if tipo not in ("DNI","CE") or not re.fullmatch("[0-9]{8}" if tipo=="DNI" else "[0-9A-Z]{6,12}",numero):
        raise ValueError("Usa 8 dígitos para DNI o de 6 a 12 caracteres alfanuméricos para CE.")
    celular=re.sub(r"[\s-]","",texto(d,"celular",22)).removeprefix("+51")
    if not re.fullmatch("9[0-9]{8}",celular):
        raise ValueError("El celular debe tener 9 dígitos y empezar en 9.")
    domicilio=texto(d,"domicilio",250)
    if len(domicilio)<6:
        raise ValueError("Escribe tu dirección completa.")
    return nombre,dict(tipo_doc=tipo,dni=numero,celular=celular,domicilio=domicilio)

def guardar(c,uid,datos,ts):
    preparar(c)
    blob=cifrador(uid).encrypt(json.dumps(datos).encode())
    c.execute("""INSERT INTO perfiles_ciudadanos VALUES(?,?,?) ON CONFLICT(usuario_id)
                 DO UPDATE SET datos=excluded.datos,actualizado=excluded.actualizado""",(uid,blob,ts))

def leer(user):
    c=db.get_db()
    resultado=dict(nombre=user["nombre"],email=user["email"],tipo_doc="DNI",dni="",domicilio="",celular="")
    if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='perfiles_ciudadanos'").fetchone():
        return resultado
    row=c.execute("SELECT datos FROM perfiles_ciudadanos WHERE usuario_id=?",(user["id"],)).fetchone()
    if row:
        try:
            resultado.update(json.loads(cifrador(user["id"]).decrypt(row[0])))
        except InvalidToken:
            resultado["error"]="No se pudo leer el perfil. Solicita al operador restaurar la clave original."
    return resultado
