import io
import os
from datetime import date

import pandas as pd
import streamlit as st

import extras as E
import logica as L

st.set_page_config(page_title="CobraFácil", layout="wide")


def clave_acceso():
    try:
        return os.environ.get("APP_CLAVE") or st.secrets.get("APP_CLAVE")
    except Exception:
        return None


if clave_acceso() and not st.session_state.get("entro"):
    st.title("CobraFácil")
    ingreso = st.text_input("Contraseña", type="password")
    if ingreso and ingreso == clave_acceso():
        st.session_state.entro = True
        st.rerun()
    elif ingreso:
        st.error("Contraseña incorrecta.")
    st.stop()

L.iniciar()
L.respaldar()

COLORES = {"Atrasado": "#f8c8dc", "Pendiente": "#fff3a3",
           "Cancelado": "#bcd9ff", "Congelado": "#f28b82"}
TIPOS = {1: "1: misma persona (2 % mensual)", 2: "2: otra persona (10 % mensual)"}


def hecho(mensaje):
    st.session_state.aviso = mensaje
    st.rerun()


def intentar(accion, mensaje, *args):
    try:
        accion(*args)
    except ValueError as e:
        st.error(str(e))
    else:
        hecho(mensaje)


def tabla(filas):
    return pd.DataFrame([{
        "N°": p["id"], "Prestamista": p["prestamista"], "Tipo": p["tipo"],
        "Fecha": date.fromisoformat(p["fecha"]).strftime("%d/%m/%Y"),
        "Cantidad": p["cantidad"] / 100, "Meses": p["meses"],
        "Vence": p["vence"].strftime("%d/%m/%Y"),
        "Interés": p["interes"] / 100, "Recargo": p["recargo"] / 100,
        "Total": p["total"] / 100, "Abonos": p["pagado"] / 100, "Saldo": p["saldo"] / 100,
        "Fecha de pago": p["fecha_pago"].strftime("%d/%m/%Y") if p["fecha_pago"] else "",
        "Estado": p["estado"], "Observaciones": p["observaciones"]} for p in filas])


st.title("CobraFácil")
if "aviso" in st.session_state:
    st.success(st.session_state.pop("aviso"))

prestamos = L.listar()
sin_pagar = [p for p in prestamos if p["saldo"] > 0]
a, b, c = st.columns(3)
a.metric("Total prestado", f"${sum(p['cantidad'] for p in prestamos) / 100:,.2f}")
b.metric("Por cobrar", f"${sum(p['saldo'] for p in sin_pagar) / 100:,.2f}")
c.metric("Saldo atrasado",
         f"${sum(p['saldo'] for p in sin_pagar if p['estado'] == 'Atrasado') / 100:,.2f}")
pronto = [p for p in sin_pagar
          if p["estado"] == "Pendiente" and (p["vence"] - date.today()).days <= 7]
if pronto:
    st.warning("Vencen en 7 días o menos: " +
               ", ".join(f"N° {p['id']} {p['prestamista']}" for p in pronto))

pagados = [p for p in prestamos if p["fecha_pago"]]
d, e = st.columns(2)
d.metric("Cobrado", f"${sum(p['pagado'] for p in prestamos) / 100:,.2f}")
e.metric("Interés y recargo ganados (préstamos pagados)",
         f"${sum(p['interes'] + p['recargo'] for p in pagados) / 100:,.2f}")

panel, nuevo, base, gestion, chat, simular, importar = st.tabs(
    ["Panel", "Nuevo préstamo", "Base de datos", "Editar y abonar", "Asistente",
     "Simulador", "Importar"])

with panel:
    if not prestamos:
        st.info("Aún no hay préstamos. Importa tu Excel o registra el primero.")
    else:
        izq, der = st.columns(2)
        resumen = pd.Series({e: sum(p["saldo"] for p in prestamos if p["estado"] == e) / 100
                             for e in COLORES})
        izq.subheader("Saldo por estado ($)")
        izq.bar_chart(resumen)
        der.subheader("Mayores saldos")
        top = sorted(sin_pagar, key=lambda p: -p["saldo"])[:5]
        der.dataframe(pd.DataFrame([{"N°": p["id"], "Prestamista": p["prestamista"],
                                     "Saldo": p["saldo"] / 100, "Vence": p["vence"],
                                     "Estado": p["estado"]} for p in top]), hide_index=True)
        mensual = pd.Series(
            [p["interes"] / 100 for p in prestamos], index=[p["fecha"][:7] for p in prestamos]
        ).groupby(level=0).sum()
        st.subheader("Interés generado por mes del préstamo ($)")
        st.bar_chart(mensual)

with nuevo:
    with st.form("nuevo", clear_on_submit=False):
        nombre = st.text_input("Prestamista")
        tipo = st.radio("Tipo", [1, 2], format_func=TIPOS.get, horizontal=True)
        fecha = st.date_input("Fecha del préstamo", date.today(), format="DD/MM/YYYY")
        cantidad = st.number_input("Cantidad ($)", min_value=0.0, step=10.0)
        plazo = st.number_input("Plazo", min_value=1, step=1)
        unidad = st.radio("Unidad del plazo", ["Meses", "Años"], horizontal=True)
        obs = st.text_area("Observaciones")
        if st.form_submit_button("Guardar préstamo"):
            intentar(L.crear, "Préstamo guardado.", nombre, tipo, fecha, cantidad,
                     int(plazo) * (12 if unidad == "Años" else 1), obs)

with base:
    c1, c2, c3, c4 = st.columns(4)
    estado = c1.selectbox("Estado", ["Todos", *COLORES])
    anios = sorted({int(p["fecha"][:4]) for p in prestamos}, reverse=True)
    anio = c2.selectbox("Año", ["Todos", *anios])
    mes = c3.selectbox("Mes", ["Todos", *range(1, 13)])
    dia = c4.selectbox("Día", ["Todos", *range(1, 32)])
    filas = [p for p in prestamos
             if estado in ("Todos", p["estado"])
             and anio in ("Todos", int(p["fecha"][:4]))
             and mes in ("Todos", int(p["fecha"][5:7]))
             and dia in ("Todos", int(p["fecha"][8:]))]
    if filas:
        df = tabla(filas)
        dinero = ["Cantidad", "Interés", "Recargo", "Total", "Abonos", "Saldo"]
        st.dataframe(df.style.format("{:,.2f}", subset=dinero).apply(
            lambda f: [f"background-color: {COLORES[f['Estado']]}; color: black"] * len(f),
            axis=1), hide_index=True)
        salida = io.BytesIO()
        with pd.ExcelWriter(salida, engine="openpyxl") as w:
            df.to_excel(w, index=False, sheet_name="Préstamos")
            for fila in w.sheets["Préstamos"].iter_rows(min_row=2):
                for celda in fila:
                    if celda.data_type == "f":
                        celda.data_type = "s"  # el texto nunca se ejecuta como fórmula
        st.download_button("Descargar en Excel", salida.getvalue(), "prestamos.xlsx")
    else:
        st.info("No hay préstamos con estos filtros." if prestamos
                else "Aún no hay préstamos. Registra el primero en «Nuevo préstamo».")

with gestion:
    if not prestamos:
        st.info("Primero registra un préstamo.")
    else:
        por_id = {p["id"]: p for p in prestamos}
        pid = st.selectbox("Préstamo", list(por_id),
                           format_func=lambda i: f"N° {i}: {por_id[i]['prestamista']}")
        p = por_id[pid]
        st.write(f"**{p['estado']}**. Total ${p['total'] / 100:,.2f}, "
                 f"saldo ${p['saldo'] / 100:,.2f}, vence {p['vence']:%d/%m/%Y}.")

        st.subheader("Abonos")
        for x in L.abonos_de(pid):
            st.write(f"{date.fromisoformat(x['fecha']):%d/%m/%Y}: ${x['valor'] / 100:,.2f}")
        if not p["fecha_pago"]:
            with st.form(f"abono{pid}", clear_on_submit=True):
                f_abono = st.date_input("Fecha de pago", date.today(), format="DD/MM/YYYY")
                valor = st.number_input("Valor ($)", min_value=0.0, step=10.0)
                if st.form_submit_button("Registrar pago"):
                    intentar(L.abonar, "Pago registrado.", pid, f_abono, valor)
        if p["pagado"] and st.button("Quitar último abono", key=f"q{pid}"):
            L.quitar_ultimo_abono(pid)
            hecho("Último abono eliminado.")

        st.download_button("Estado de cuenta en PDF", E.recibo(p, L.abonos_de(pid)),
                           f"prestamo_{pid}.pdf", "application/pdf")
        with st.form(f"tel{pid}"):
            tel = st.text_input("Teléfono con código de país", p["telefono"])
            if st.form_submit_button("Guardar teléfono"):
                with L.conectar() as con:
                    con.execute("UPDATE prestamos SET telefono=? WHERE id=?", (tel.strip(), pid))
                hecho("Teléfono guardado.")
        if p["saldo"] and E.whatsapp(p):
            st.link_button("Enviar recordatorio por WhatsApp", E.whatsapp(p))

        st.subheader("Editar")
        with st.form(f"editar{pid}"):
            nombre = st.text_input("Prestamista", p["prestamista"])
            tipo = st.radio("Tipo", [1, 2], p["tipo"] - 1, format_func=TIPOS.get)
            fecha = st.date_input("Fecha del préstamo", date.fromisoformat(p["fecha"]),
                                  format="DD/MM/YYYY")
            cantidad = st.number_input("Cantidad ($)", min_value=0.0,
                                       value=p["cantidad"] / 100)
            meses = st.number_input("Plazo en meses", min_value=1, value=p["meses"])
            obs = st.text_area("Observaciones", p["observaciones"])
            congelar = st.checkbox("Congelado (detiene el recargo)",
                                   bool(p["congelado_desde"]))
            desde = st.date_input("Congelado desde", date.fromisoformat(p["congelado_desde"])
                                  if p["congelado_desde"] else date.today(),
                                  format="DD/MM/YYYY")
            st.caption("Al descongelar, el recargo cuenta también los días congelados.")
            if st.form_submit_button("Guardar cambios"):
                intentar(L.editar, "Cambios guardados.", pid, nombre, tipo, fecha, cantidad,
                         int(meses), obs, desde if congelar else None)

        seguro = st.checkbox("Confirmo que quiero eliminar este préstamo y sus abonos",
                             key=f"s{pid}")
        if st.button("Eliminar préstamo", disabled=not seguro, key=f"e{pid}"):
            L.eliminar(pid)
            hecho("Préstamo eliminado.")

with chat:
    st.caption("Pregunta con tus palabras: ¿quién debe más?, ¿qué vence esta semana?, "
               "¿a quién cobro primero?")
    proveedor = st.selectbox("Cerebro del asistente", ["Gemini", "Ollama", "Sin IA"])
    modelo = clave = ""
    if proveedor == "Gemini":
        modelo = st.text_input("Modelo", "gemini-3.5-flash-lite")
        archivo_clave = L.CARPETA / "clave_ia.txt"
        clave = (os.environ.get("GEMINI_API_KEY")
                 or (archivo_clave.read_text().strip() if archivo_clave.exists() else "")
                 or st.text_input("Clave de Gemini (aistudio.google.com)", type="password"))
        st.caption("Solo se envían N° de cliente, saldos, fechas y estados; "
                   "los nombres se quedan en tu computadora.")
    elif proveedor == "Ollama":
        modelo = st.text_input("Modelo", "llama3.2")
    with st.form("chat", clear_on_submit=True):
        q = st.text_input("Tu pregunta")
        enviar = st.form_submit_button("Preguntar")
    if enviar and q.strip():
        r = None
        if proveedor != "Sin IA":
            try:
                r = E.ia(q, prestamos, proveedor, modelo, clave) + \
                    "\n\n*Respuesta de IA: verifica las cifras en la base de datos.*"
            except Exception:
                st.warning("No pude usar la IA (clave, internet o modelo). Respondo con reglas.")
        r = r or E.asistente(q, prestamos)
        st.session_state.respuesta = r or "No entendí. Prueba con: ¿quiénes deben?"
    if "respuesta" in st.session_state:
        st.markdown(st.session_state.respuesta)

with simular:
    monto = st.number_input("Monto a simular ($)", min_value=0.0, value=100.0, step=10.0)
    t_sim = st.radio("Tipo de préstamo", [1, 2], format_func=TIPOS.get)
    n = st.number_input("Meses a simular", min_value=1, step=1)
    interes = monto * float(L.TASAS[t_sim]) * n
    st.write(f"Interés ${interes:,.2f}. Total ${monto + interes:,.2f}. "
             f"Cada día de atraso suma ${monto * 0.01:,.2f}.")

with importar:
    archivo = st.file_uploader("Tu archivo de Excel", ["xlsx", "xlsm"])
    if archivo:
        libro = pd.ExcelFile(archivo)
        hoja = st.selectbox("Hoja", libro.sheet_names)
        titulo = st.number_input("Fila de los títulos", min_value=1, value=1)
        df = libro.parse(hoja, header=titulo - 1)
        df.columns = df.columns.astype(str)
        st.dataframe(df.head())
        col = {}
        for campo, texto in [("prestamista", "Prestamista"), ("tipo", "Tipo (1 o 2)"),
                             ("fecha", "Fecha del préstamo"), ("cantidad", "Cantidad"),
                             ("meses", "Meses"), ("fecha_pago", "Fecha de pago (opcional)"),
                             ("abonos", "Abonos (opcional)"),
                             ("observaciones", "Observaciones (opcional)")]:
            opciones = [None, *df.columns]
            col[campo] = st.selectbox(
                texto, opciones, format_func=lambda x: x or "(ninguna)",
                index=opciones.index(E.adivinar(campo, df.columns)),
                key=f"{campo}_{hoja}_{titulo}")
        if st.button("Importar préstamos"):
            if not all(col[k] for k in ("prestamista", "tipo", "fecha", "cantidad", "meses")):
                st.error("Elige las cinco columnas obligatorias.")
            else:
                L.respaldar()
                total, omitidos, errores = E.importar(df, col, titulo + 1)
                if errores:
                    st.error("No se importó nada. Corrige estas filas:\n\n" +
                             "\n\n".join(errores[:20]))
                else:
                    hecho(f"Importados: {total}. Repetidos omitidos: {omitidos}.")
