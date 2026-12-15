"""Riesgo de mora, evaluación de solicitantes, cobranza y cosechas.
Reglas transparentes: cada resultado trae sus razones. Se ajustan con datos reales."""
from datetime import date

from extras import norm


def usd(c):
    return f"${c / 100:,.2f}"


def previos(nombre, todos, excluir=None):
    n = norm(nombre.strip())
    return [q for q in todos if norm(q["prestamista"]) == n and q["id"] != excluir]


def nivel(pts, alto=60, medio=35):
    return "Alto" if pts >= alto else "Medio" if pts >= medio else "Bajo"


def riesgo(p, todos, hoy=None):
    """Riesgo de que un préstamo pendiente caiga en mora (0 a 100). None si no aplica."""
    hoy = hoy or date.today()
    if p["estado"] != "Pendiente":
        return None
    pts, razones = 10, []
    dias = (p["vence"] - hoy).days
    for limite, extra in ((7, 25), (15, 15), (30, 8)):
        if dias <= limite:
            pts += extra
            razones.append(f"vence en {max(dias, 0)} días")
            break
    ant = previos(p["prestamista"], todos, p["id"])
    tarde = [q for q in ant if q["estado"] == "Atrasado"]
    if tarde:
        pts += min(20 * len(tarde), 40)
        razones.append(f"{len(tarde)} préstamo(s) anterior(es) con atraso")
    elif any(q["estado"] == "Cancelado" for q in ant):
        pts -= 10
        razones.append("pagó a tiempo préstamos anteriores")
    inicio = date.fromisoformat(p["fecha"])
    avance = (hoy - inicio).days / max((p["vence"] - inicio).days, 1)
    pagado = p["pagado"] / p["total"] if p["total"] else 0
    if pagado >= 0.5:
        pts -= 20
        razones.append(f"ya pagó el {pagado:.0%}")
    elif pagado == 0 and avance >= 0.5:
        pts += 10
        razones.append("sin abonos y ya pasó la mitad del plazo")
    pts = max(0, min(100, pts))
    return {"puntos": pts, "nivel": nivel(pts), "razones": razones or ["sin señales de alerta"]}


def evaluar(nombre, cantidad, meses, todos):
    """Puntaje explicable (0 a 100) de un solicitante según su historial interno.
    cantidad en centavos. La decisión final es siempre del oficial."""
    ant = previos(nombre, todos)
    if not ant:
        return {"puntaje": 50, "veredicto": "Revisar con cuidado", "limite": None,
                "razones": ["Sin historial en la cooperativa: pide comprobantes de ingresos."]}
    pts, razones = 60, []
    buenos = [q for q in ant if q["estado"] == "Cancelado"]
    en_mora = [q for q in ant if q["estado"] == "Atrasado" and q["saldo"] > 0]
    pagados_tarde = [q for q in ant if q["estado"] == "Atrasado" and q["saldo"] == 0]
    if buenos:
        pts += min(8 * len(buenos), 24)
        razones.append(f"+ {len(buenos)} préstamo(s) pagado(s) a tiempo")
    if pagados_tarde:
        pts -= 10 * len(pagados_tarde)
        razones.append(f"- {len(pagados_tarde)} préstamo(s) pagado(s) con atraso")
    if en_mora:
        pts -= 30 * len(en_mora)
        razones.append(f"- {len(en_mora)} préstamo(s) actualmente en mora")
    mayor = max(q["cantidad"] for q in ant)
    deuda = sum(q["saldo"] for q in ant)
    if deuda + cantidad > 3 * mayor:
        pts -= 15
        razones.append(f"- el monto más su deuda actual superan 3 veces lo que ha manejado ({usd(mayor)})")
    if meses > 12:
        pts -= 5
        razones.append("- plazo mayor a 12 meses")
    pts = max(0, min(100, pts))
    veredicto = ("Favorable" if pts >= 70 else "Revisar con cuidado" if pts >= 45
                 else "No recomendado")
    limite = int(1.5 * max(q["cantidad"] for q in buenos)) if buenos and not en_mora else None
    return {"puntaje": pts, "veredicto": veredicto, "razones": razones, "limite": limite}


def accion_cobranza(p, hoy=None):
    """Tono, canal y mensaje sugeridos para un préstamo con saldo."""
    hoy = hoy or date.today()
    dias = (hoy - p["vence"]).days
    n, v, s = p["prestamista"], f"{p['vence']:%d/%m/%Y}", usd(p["saldo"])
    if dias <= 0:
        tono, canal = "Recordatorio", "WhatsApp"
        msg = (f"Hola {n}, le recordamos que su préstamo N° {p['id']} vence el {v}. "
               f"Saldo: {s}. ¡Gracias por su puntualidad!")
    elif dias <= 15:
        tono, canal = "Amable", "WhatsApp"
        msg = (f"Hola {n}, su préstamo N° {p['id']} venció el {v} y tiene un saldo de {s}. "
               "¿Podemos coordinar su pago esta semana? Gracias.")
    elif dias <= 45:
        tono, canal = "Firme", "Llamada"
        msg = (f"Estimado/a {n}, su préstamo N° {p['id']} lleva {dias} días de atraso, "
               f"con saldo de {s} incluido el recargo. Le pedimos acercarse a la oficina "
               "esta semana para acordar el pago.")
    else:
        tono, canal = "Formal", "Visita o llamada del jefe de crédito"
        msg = (f"Estimado/a {n}, su préstamo N° {p['id']} acumula {dias} días de atraso, "
               f"con saldo de {s}. Le solicitamos comunicarse con la oficina de la "
               "cooperativa para regularizar su situación.")
    prioridad = p["saldo"] / 100 * (1 + max(dias, 0) / 30)
    return {"tono": tono, "canal": canal, "mensaje": msg, "dias": max(dias, 0),
            "prioridad": prioridad}


def cosechas(todos):
    """Por mes de desembolso: cantidad de préstamos, monto y % con atraso."""
    meses = {}
    for p in todos:
        m = meses.setdefault(p["fecha"][:7], [0, 0, 0])
        m[0] += 1
        m[1] += p["cantidad"]
        m[2] += p["estado"] == "Atrasado"
    return {k: {"préstamos": v[0], "monto": v[1] / 100, "% atrasados": 100 * v[2] / v[0]}
            for k, v in sorted(meses.items())}
