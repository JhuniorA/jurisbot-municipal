"""Anonimización y hash de IP (Ley N.° 29733: minimización de datos)."""
import hashlib
import os
import re

_PATRONES = [
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[EMAIL]"),
    (re.compile(r"\b(?:10|20)\d{9}\b"), "[RUC]"),
    (re.compile(r"(?<!\d)9\d{8}(?!\d)"), "[TEL]"),
    (re.compile(r"(?<!\d)\d{8}(?!\d)"), "[DNI]"),
    (re.compile(r"\b[A-Z0-9]{3}-\d{3}\b", re.I), "[PLACA]"),
    (re.compile(r"\b[A-Z]{0,5}-?\d{6,}\b", re.I), "[COD]"),
]


def hash_ip(ip):
    sal = os.getenv("IP_HASH_SALT", "")
    return hashlib.sha256(f"{sal}|{ip}".encode()).hexdigest()[:32]


def anonymize(texto, maxlen=200):
    t = texto or ""
    for rx, rep in _PATRONES:
        t = rx.sub(rep, t)
    t = re.sub(r"\s+", " ", t).strip()
    return t[:maxlen]
