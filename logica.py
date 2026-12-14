"""Datos y reglas de CobraFácil. El dinero se guarda en centavos."""
import calendar
import sqlite3
from contextlib import contextmanager
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

CARPETA = Path(__file__).parent
DB = CARPETA / "cobrafacil.db"
TASAS = {1: Decimal("0.02"), 2: Decimal("0.10")}  # mensual
MORA_DIARIA = Decimal("0.01")  # sobre la cantidad prestada


@contextmanager
def conectar():
    con = sqlite3.connect(DB, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    try:
        with con:  # confirma o revierte la transacción
            yield con
    finally:
        con.close()


def iniciar():
    with conectar() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS prestamos(
          id INTEGER PRIMARY KEY, prestamista TEXT NOT NULL,
          tipo INTEGER NOT NULL CHECK(tipo IN (1,2)), fecha TEXT NOT NULL,
          cantidad INTEGER NOT NULL CHECK(cantidad > 0),
          meses INTEGER NOT NULL CHECK(meses > 0),
          congelado_desde TEXT, observaciones TEXT NOT NULL DEFAULT '');
        CREATE TABLE IF NOT EXISTS abonos(
          id INTEGER PRIMARY KEY,
          prestamo_id INTEGER NOT NULL REFERENCES prestamos(id) ON DELETE CASCADE,
          fecha TEXT NOT NULL, valor INTEGER NOT NULL CHECK(valor > 0));
        """)
        columnas = [c["name"] for c in con.execute("PRAGMA table_info(prestamos)")]
        if "telefono" not in columnas:
            con.execute("ALTER TABLE prestamos ADD COLUMN telefono TEXT NOT NULL DEFAULT ''")


def respaldar():
    """Una copia por día en la carpeta respaldos."""
    destino = CARPETA / "respaldos" / f"cobrafacil_{date.today()}.db"
    if destino.exists() or not DB.exists():
        return
    destino.parent.mkdir(exist_ok=True)
    origen, copia = sqlite3.connect(DB), sqlite3.connect(destino)
    with copia:
        origen.backup(copia)
    origen.close()
    copia.close()


def centavos(valor):
    return int((Decimal(str(valor)) * 100).quantize(Decimal("1"), ROUND_HALF_UP))


def sumar_meses(fecha, meses):
    anio, mes = divmod(fecha.month - 1 + meses, 12)
    anio, mes = fecha.year + anio, mes + 1
    return date(anio, mes, min(fecha.day, calendar.monthrange(anio, mes)[1]))


def valores(p, corte):
    """Vencimiento, interés y recargo (en centavos) a una fecha de corte."""
    vence = sumar_meses(date.fromisoformat(p["fecha"]), p["meses"])
    if p["congelado_desde"]:
        corte = min(corte, date.fromisoformat(p["congelado_desde"]))
    dias = max((corte - vence).days, 0)
    base = Decimal(p["cantidad"])
    interes = int((base * TASAS[p["tipo"]] * p["meses"]).quantize(Decimal("1"), ROUND_HALF_UP))
    recargo = int((base * MORA_DIARIA * dias).quantize(Decimal("1"), ROUND_HALF_UP))
    return vence, interes, recargo


def calcular(p, abonos, hoy=None):
    hoy = hoy or date.today()
    pagado, fecha_pago = 0, None
    for a in sorted(abonos, key=lambda a: a["fecha"]):
        pagado += a["valor"]
        dia = date.fromisoformat(a["fecha"])
        _, interes, recargo = valores(p, dia)
        if fecha_pago is None and pagado >= p["cantidad"] + interes + recargo:
            fecha_pago = dia
    vence, interes, recargo = valores(p, fecha_pago or hoy)
    total = p["cantidad"] + interes + recargo
    if fecha_pago:
        estado = "Cancelado" if fecha_pago <= vence else "Atrasado"
    elif p["congelado_desde"]:
        estado = "Congelado"
    else:
        estado = "Atrasado" if hoy > vence else "Pendiente"
    return {**dict(p), "vence": vence, "interes": interes, "recargo": recargo,
            "total": total, "pagado": pagado, "saldo": max(total - pagado, 0),
            "fecha_pago": fecha_pago, "estado": estado}


def listar():
    with conectar() as con:
        prestamos = con.execute("SELECT * FROM prestamos ORDER BY id").fetchall()
        abonos = con.execute("SELECT * FROM abonos ORDER BY fecha, id").fetchall()
    return [calcular(p, [a for a in abonos if a["prestamo_id"] == p["id"]])
            for p in prestamos]


def abonos_de(pid):
    with conectar() as con:
        return con.execute("SELECT * FROM abonos WHERE prestamo_id=? ORDER BY fecha, id",
                           (pid,)).fetchall()


def validar(nombre, fecha, cantidad, meses):
    if not nombre.strip():
        raise ValueError("Escribe el nombre del prestamista.")
    if fecha > date.today():
        raise ValueError("La fecha del préstamo no puede ser futura.")
    if centavos(cantidad) <= 0 or meses <= 0:
        raise ValueError("La cantidad y el plazo deben ser mayores que cero.")


def crear(nombre, tipo, fecha, cantidad, meses, obs=""):
    validar(nombre, fecha, cantidad, meses)
    with conectar() as con:
        return con.execute(
            "INSERT INTO prestamos(prestamista,tipo,fecha,cantidad,meses,observaciones)"
            " VALUES(?,?,?,?,?,?)",
            (nombre.strip(), tipo, fecha.isoformat(), centavos(cantidad), meses, obs.strip())
        ).lastrowid


def editar(pid, nombre, tipo, fecha, cantidad, meses, obs, congelado_desde):
    validar(nombre, fecha, cantidad, meses)
    previos = abonos_de(pid)
    if previos and fecha.isoformat() > previos[0]["fecha"]:
        raise ValueError("La fecha del préstamo no puede ser posterior a su primer abono.")
    if congelado_desde and not fecha <= congelado_desde <= date.today():
        raise ValueError("La fecha de congelado debe estar entre el préstamo y hoy.")
    with conectar() as con:
        con.execute(
            "UPDATE prestamos SET prestamista=?,tipo=?,fecha=?,cantidad=?,meses=?,"
            "observaciones=?,congelado_desde=? WHERE id=?",
            (nombre.strip(), tipo, fecha.isoformat(), centavos(cantidad), meses, obs.strip(),
             congelado_desde.isoformat() if congelado_desde else None, pid))


def abonar(pid, fecha, valor):
    p = next(x for x in listar() if x["id"] == pid)
    previos = abonos_de(pid)
    minima = date.fromisoformat(previos[-1]["fecha"] if previos else p["fecha"])
    if p["fecha_pago"]:
        raise ValueError("Este préstamo ya está pagado.")
    if not minima <= fecha <= date.today():
        raise ValueError(f"La fecha debe estar entre {minima:%d/%m/%Y} y hoy.")
    _, interes, recargo = valores(p, fecha)
    saldo = p["cantidad"] + interes + recargo - p["pagado"]
    if not 0 < centavos(valor) <= saldo:
        raise ValueError(f"El abono debe ser mayor que 0 y máximo ${saldo / 100:,.2f}.")
    with conectar() as con:
        con.execute("INSERT INTO abonos(prestamo_id,fecha,valor) VALUES(?,?,?)",
                    (pid, fecha.isoformat(), centavos(valor)))


def quitar_ultimo_abono(pid):
    with conectar() as con:
        con.execute("DELETE FROM abonos WHERE id=(SELECT id FROM abonos WHERE prestamo_id=?"
                    " ORDER BY fecha DESC, id DESC LIMIT 1)", (pid,))


def eliminar(pid):
    with conectar() as con:
        con.execute("DELETE FROM prestamos WHERE id=?", (pid,))
