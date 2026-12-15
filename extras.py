"""Recibo PDF, WhatsApp, importación de Excel y asistente."""
import json
import re
import unicodedata
import urllib.request
from datetime import date, datetime, timedelta
from urllib.parse import quote

import pandas as pd
from fpdf import FPDF

import logica as L

f = lambda d: d.strftime("%d/%m/%Y")
usd = lambda c: f"${c / 100:,.2f}"


def norm(t):
    t = unicodedata.normalize("NFD", str(t).lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def recibo(p, abonos):
    pdf = FPDF()
    pdf.add_page()
    lineas = ["CobraFácil - Estado de cuenta", f"Emitido: {f(date.today())}",
              f"Préstamo N° {p['id']} - {p['prestamista']}",
              f"Prestado: {usd(p['cantidad'])} el {f(date.fromisoformat(p['fecha']))}",
              f"Vence: {f(p['vence'])}", f"Interés: {usd(p['interes'])}",
              f"Recargo: {usd(p['recargo'])}", f"Total: {usd(p['total'])}", "Pagos:"]
    lineas += [f"  {f(date.fromisoformat(a['fecha']))}: {usd(a['valor'])}" for a in abonos]
    lineas += [f"Saldo: {usd(p['saldo'])}", f"Estado: {p['estado']}"]
    pdf.set_font("Helvetica", size=12)
    for t in lineas:
        pdf.multi_cell(0, 8, t.encode("latin-1", "replace").decode("latin-1"),
                       new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


def whatsapp(p, texto=None):
    tel = re.sub(r"\D", "", p["telefono"])
    texto = texto or (f"Hola {p['prestamista']}, le recordamos que su préstamo N° {p['id']} "
             f"tiene un saldo de {usd(p['saldo'])} y fecha de vencimiento {f(p['vence'])}.")
    return f"https://wa.me/{tel}?text={quote(texto)}" if len(tel) >= 10 else None


def leer_fecha(v):
    if isinstance(v, (datetime, date)):
        return v.date() if isinstance(v, datetime) else v
    for formato in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(str(v).strip(), formato).date()
        except ValueError:
            pass
    raise ValueError(f"fecha no válida: {v}")


def leer_numero(v):
    if isinstance(v, (int, float)):
        return float(v)
    t = re.sub(r"[$\s]", "", str(v))
    m = re.fullmatch(r"(.*?)(?:[.,](\d{1,2}))?", t)
    return float(re.sub(r"[.,]", "", m[1]) + "." + (m[2] or "0"))


PISTAS = {"prestamista": ["prestamista", "nombre", "cliente", "socio"], "tipo": ["tipo"],
          "fecha": ["fecha del prestamo", "fecha prestamo", "fecha"],
          "cantidad": ["cantidad", "monto", "capital"], "meses": ["meses", "plazo"],
          "fecha_pago": ["fecha de pago", "fecha pago"], "abonos": ["abono"],
          "observaciones": ["observ", "nota"]}


def adivinar(campo, columnas):
    for pista in PISTAS[campo]:
        for c in columnas:
            if pista in norm(c) and (campo == "fecha_pago" or "pago" not in norm(c)):
                return c
    return None


def importar(df, col, fila_inicial):
    """Importa todo o nada. col: campo -> nombre de columna o None."""
    errores, nuevos, omitidos = [], [], 0
    existentes = {(p["prestamista"], p["fecha"], p["cantidad"], p["meses"]) for p in L.listar()}
    for i, r in enumerate(df.to_dict("records")):
        dato = lambda k: r[col[k]] if col.get(k) and pd.notna(r[col[k]]) else None
        if dato("prestamista") is None and dato("cantidad") is None:
            continue
        try:
            nombre = str(dato("prestamista") or "")
            fecha = leer_fecha(dato("fecha"))
            cantidad, meses = leer_numero(dato("cantidad")), int(leer_numero(dato("meses")))
            tipo = int(leer_numero(dato("tipo")))
            if tipo not in L.TASAS:
                raise ValueError("el tipo debe ser 1 o 2")
            L.validar(nombre, fecha, cantidad, meses)
            clave = (nombre.strip(), fecha.isoformat(), L.centavos(cantidad), meses)
            if clave in existentes:
                omitidos += 1
                continue
            p = {"fecha": fecha.isoformat(), "cantidad": clave[2], "meses": meses,
                 "tipo": tipo, "congelado_desde": None}
            obs, pago = str(dato("observaciones") or ""), None
            if dato("fecha_pago") is not None:
                dia = leer_fecha(dato("fecha_pago"))
                if not fecha <= dia <= date.today():
                    raise ValueError("fecha de pago fuera de rango")
                _, interes, recargo = L.valores(p, dia)
                pago = (dia.isoformat(), p["cantidad"] + interes + recargo)
            elif dato("abonos") is not None and leer_numero(dato("abonos")) > 0:
                valor = L.centavos(leer_numero(dato("abonos")))
                if valor >= p["cantidad"] + L.valores(p, fecha)[1]:
                    raise ValueError("abonos cubren la deuda: falta la fecha de pago")
                pago = (fecha.isoformat(), valor)
                obs += " (abono importado sin fecha)"
            nuevos.append((nombre.strip(), tipo, fecha.isoformat(), clave[2], meses, obs, pago))
        except (ValueError, TypeError) as e:
            errores.append(f"Fila {i + fila_inicial}: {e}")
    if errores:
        return 0, omitidos, errores
    with L.conectar() as con:
        for *datos, pago in nuevos:
            pid = con.execute("INSERT INTO prestamos(prestamista,tipo,fecha,cantidad,meses,"
                              "observaciones) VALUES(?,?,?,?,?,?)", datos).lastrowid
            if pago:
                con.execute("INSERT INTO abonos(prestamo_id,fecha,valor) VALUES(?,?,?)",
                            (pid, *pago))
    return len(nuevos), omitidos, []


def asistente(pregunta, prestamos, hoy=None):
    """Respuestas exactas por palabras clave. None si no entiende."""
    q, hoy = norm(pregunta), hoy or date.today()
    deben = sorted((p for p in prestamos if p["saldo"]), key=lambda p: p["vence"])
    linea = lambda p: (f"- N° {p['id']} {p['prestamista']}: {usd(p['saldo'])}, "
                       f"vence {f(p['vence'])} ({p['estado']})")
    lista = lambda t, ps: (f"{t}: {len(ps)}\n\n" + "\n".join(map(linea, ps)) +
                           f"\n\nSaldo: {usd(sum(p['saldo'] for p in ps))}") if ps else f"{t}: ninguno."
    if q.startswith("como"):
        return ("Registrar: «Nuevo préstamo». Cobrar o editar: «Editar y abonar». "
                "Traer tu Excel: «Importar». Filtrar y descargar: «Base de datos».")
    m = re.search(r"(?:prestamo|n°|numero)\s*(\d+)", q)
    nombres = [p for p in prestamos
               if re.search(rf"\b{re.escape(norm(p['prestamista']))}\b", q)]
    elegidos = [p for p in prestamos if m and p["id"] == int(m[1])] or nombres
    if elegidos:
        return lista("Préstamos encontrados", elegidos)
    if "venc" in q and "vencid" not in q:
        n = re.search(r"(\d+)\s*dia", q)
        dias = int(n[1]) if n else 0 if "hoy" in q else 7 if "semana" in q else 30
        return lista(f"Vencen de hoy en {dias} días",
                     [p for p in deben if hoy <= p["vence"] <= hoy + timedelta(dias)
                      and p["estado"] != "Congelado"])
    for clave, estado in (("atrasad", "Atrasado"), ("moros", "Atrasado"), ("vencid", "Atrasado"),
                          ("pendient", "Pendiente"), ("congelad", "Congelado")):
        if clave in q:
            return lista(estado, [p for p in deben if p["estado"] == estado])
    if "cancelad" in q or "pagaron" in q:
        pagados = [p for p in prestamos if p["estado"] == "Cancelado"]
        return f"Cancelados: {len(pagados)}\n\n" + "\n".join(map(linea, pagados))
    if re.search(r"deb|por cobrar|deud", q):
        return lista("Deben actualmente", deben)
    return None


def ia(pregunta, prestamos, proveedor, modelo, clave="", historial=()):
    """IA generativa. Los nombres no salen del programa: se envían como Cliente-N."""
    datos = "\n".join(f"Cliente-{p['id']}; saldo {usd(p['saldo'])}; vence {f(p['vence'])}; "
                       f"{p['estado']}" for p in prestamos)
    sistema = ("Eres el asistente de una cooperativa de préstamos. Responde en español, "
               "breve y claro. Para datos de los préstamos usa solo esta lista y escribe cada "
               f"cliente exactamente como Cliente-N. Hoy es {f(date.today())}. "
               f"Total por cobrar: {usd(sum(p['saldo'] for p in prestamos))}.\n{datos}")
    mensajes = [{"role": h["rol"], "text": h["raw"]} for h in historial[-6:]]
    mensajes.append({"role": "user", "text": pregunta})
    if proveedor == "Gemini":
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent"
        cuerpo = {"systemInstruction": {"parts": [{"text": sistema}]},
                  "contents": [{"role": "model" if m["role"] == "assistant" else "user",
                                "parts": [{"text": m["text"]}]} for m in mensajes]}
        cabeceras = {"Content-Type": "application/json", "x-goog-api-key": clave}
    else:
        url = "http://localhost:11434/api/chat"
        cuerpo = {"model": modelo, "stream": False, "messages": [
            {"role": "system", "content": sistema},
            *({"role": m["role"], "content": m["text"]} for m in mensajes)]}
        cabeceras = {"Content-Type": "application/json"}
    req = urllib.request.Request(url, json.dumps(cuerpo).encode(), cabeceras)
    with urllib.request.urlopen(req, timeout=60) as r:
        datos_r = json.load(r)
    return (datos_r["candidates"][0]["content"]["parts"][0]["text"] if proveedor == "Gemini"
            else datos_r["message"]["content"])


def poner_nombres(texto, prestamos):
    nombres = {p["id"]: p["prestamista"] for p in prestamos}
    return re.sub(r"Cliente-(\d+)", lambda m: f"N° {m[1]} {nombres.get(int(m[1]), '')}".strip(),
                  texto)


def responder(pregunta, prestamos, historial, clave=""):
    """Elige sola la IA disponible: Gemini, luego Ollama local, luego reglas."""
    intentos = ([("Gemini", "gemini-3.5-flash-lite")] if clave else []) + [("Ollama", "llama3.2")]
    for proveedor, modelo in intentos:
        try:
            raw = ia(pregunta, prestamos, proveedor, modelo, clave, historial)
            return {"texto": poner_nombres(raw, prestamos), "raw": raw}
        except Exception:
            continue
    r = asistente(pregunta, prestamos) or (
        "No pude conectar con la IA y no entendí la pregunta. Prueba con: ¿quiénes deben?")
    return {"texto": r, "raw": r}


def leer_documento(datos, mime, clave, modelo="gemini-3.5-flash-lite"):
    """Gemini lee la foto o PDF de un documento y extrae los datos para la ficha."""
    import base64
    pedido = ("Lee este documento de una solicitud de crédito. Devuelve en español una lista "
              "con: tipo de documento, nombre, número de documento, ingresos o montos, fechas "
              "y cualquier dato relevante para evaluar un crédito. Si falta algo importante "
              "o el documento es ilegible, dilo al final. No inventes datos.")
    cuerpo = {"contents": [{"parts": [
        {"inline_data": {"mime_type": mime, "data": base64.b64encode(datos).decode()}},
        {"text": pedido}]}]}
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent"
    req = urllib.request.Request(url, json.dumps(cuerpo).encode(),
                                 {"Content-Type": "application/json", "x-goog-api-key": clave})
    with urllib.request.urlopen(req, timeout=90) as r:
        return json.load(r)["candidates"][0]["content"]["parts"][0]["text"]
