import io
import os
from datetime import date

import pandas as pd
import streamlit as st

import extras as E
import inteligencia as IA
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

panel, nuevo, base, gestion, cobranza, documentos, simular, importar = st.tabs(
    ["Panel", "Nuevo préstamo", "Base de datos", "Editar y abonar", "Cobranza",
     "Documentos", "Simulador", "Importar"])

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

        st.subheader("Alerta temprana de mora")
        alertas = [(p, IA.riesgo(p, prestamos)) for p in prestamos]
        alertas = sorted([(p, r) for p, r in alertas if r and r["nivel"] != "Bajo"],
                         key=lambda x: -x[1]["puntos"])
        if alertas:
            st.dataframe(pd.DataFrame([{
                "N°": p["id"], "Prestamista": p["prestamista"], "Riesgo": r["nivel"],
                "Puntos": r["puntos"], "Vence": p["vence"], "Saldo": p["saldo"] / 100,
                "Por qué": "; ".join(r["razones"])} for p, r in alertas]), hide_index=True)
        else:
            st.success("Ningún préstamo pendiente tiene riesgo alto o medio.")
        st.caption("Reglas claras que se ajustan con tu historial; no es una predicción exacta.")
        st.subheader("Atrasos por mes de desembolso (%)")
        st.bar_chart(pd.DataFrame(IA.cosechas(prestamos)).T["% atrasados"])

with nuevo:
    with st.expander("Evaluar solicitante antes de aprobar"):
        e1, e2, e3 = st.columns(3)
        ev_nombre = e1.text_input("Nombre", key="ev_n")
        ev_monto = e2.number_input("Cantidad ($)", min_value=0.0, step=10.0, key="ev_m")
        ev_meses = e3.number_input("Meses", min_value=1, step=1, key="ev_p")
        if st.button("Evaluar") and ev_nombre.strip() and ev_monto > 0:
            r = IA.evaluar(ev_nombre, L.centavos(ev_monto), int(ev_meses), prestamos)
            st.metric("Puntaje", f"{r['puntaje']}/100", r["veredicto"], delta_color="off")
            for x in r["razones"]:
                st.write("• " + x)
            if r["limite"]:
                st.write(f"Monto sugerido máximo: ${r['limite'] / 100:,.2f}")
            st.caption("Es una guía basada en su historial con la cooperativa. "
                       "La decisión final es del oficial de crédito.")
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


def clave_gemini():
    archivo = L.CARPETA / "clave_ia.txt"
    try:
        return (os.environ.get("GEMINI_API_KEY") or st.secrets.get("GEMINI_API_KEY")
                or (archivo.read_text().strip() if archivo.exists() else ""))
    except Exception:
        return ""


@st.dialog("Asistente", width="large")
def ventana_asistente():
    hist = st.session_state.setdefault("hist", [])
    with st.container(height=330):
        if not hist:
            st.caption("Pregúntame lo que quieras sobre tus préstamos: ¿quién debe más?, "
                       "¿qué vence esta semana?, ¿a quién cobro primero?")
        for m in hist:
            with st.chat_message(m["rol"]):
                st.markdown(m["texto"])
    with st.form("chat", clear_on_submit=True, border=False):
        q = st.text_input("Escribe tu pregunta", label_visibility="collapsed",
                          placeholder="Escribe tu pregunta")
        enviar = st.form_submit_button("Enviar", type="primary")
    if enviar and q.strip():
        r = E.responder(q.strip(), prestamos, hist, clave_gemini())
        hist += [{"rol": "user", "texto": q.strip(), "raw": q.strip()},
                 {"rol": "assistant", **r}]
        st.rerun(scope="fragment")
    if hist and st.button("Borrar conversación"):
        hist.clear()
        st.rerun(scope="fragment")


st.markdown("""<style>
.st-key-boton_ia{position:fixed;bottom:1rem;left:1rem;z-index:1000;width:auto}
.st-key-boton_ia button{border-radius:2rem;box-shadow:0 2px 8px rgba(0,0,0,.3)}
</style>""", unsafe_allow_html=True)
with st.container(key="boton_ia"):
    if st.button("💬 Preguntar a la IA", type="primary"):
        ventana_asistente()

with cobranza:
    acciones = sorted(((p, IA.accion_cobranza(p)) for p in sin_pagar
                       if p["estado"] in ("Atrasado", "Pendiente")
                       and (p["estado"] == "Atrasado" or (p["vence"] - date.today()).days <= 7)),
                      key=lambda x: -x[1]["prioridad"])
    if not acciones:
        st.success("Hoy no hay gestiones de cobranza pendientes.")
    else:
        st.dataframe(pd.DataFrame([{
            "N°": p["id"], "Prestamista": p["prestamista"], "Estado": p["estado"],
            "Días de atraso": a["dias"], "Saldo": p["saldo"] / 100, "Tono": a["tono"],
            "Canal sugerido": a["canal"]} for p, a in acciones]), hide_index=True)
        por_cob = {p["id"]: (p, a) for p, a in acciones}
        elegido = st.selectbox("Preparar mensaje para", list(por_cob),
                               format_func=lambda i: f"N° {i}: {por_cob[i][0]['prestamista']}")
        p, a = por_cob[elegido]
        texto = st.text_area("Mensaje (puedes editarlo)", a["mensaje"], key=f"msg{elegido}")
        enlace = E.whatsapp(p, texto)
        if enlace:
            st.link_button("Abrir en WhatsApp", enlace)
        else:
            st.caption("Falta el teléfono: guárdalo en «Editar y abonar» con código de país.")

with documentos:
    st.caption("Sube la foto o el PDF de una cédula, rol de pagos o factura. La IA extrae los "
               "datos. El archivo se envía a Google: usa solo documentos que el socio autorizó.")
    clave_doc = clave_gemini()
    if not clave_doc:
        st.info("Esta función necesita la clave de Gemini en Secrets (GEMINI_API_KEY).")
    archivo_doc = st.file_uploader("Documento", ["jpg", "jpeg", "png", "pdf"], key="doc")
    if archivo_doc and clave_doc and st.button("Leer documento"):
        mime = {"pdf": "application/pdf", "png": "image/png"}.get(
            archivo_doc.name.rsplit(".", 1)[-1].lower(), "image/jpeg")
        try:
            st.markdown(E.leer_documento(archivo_doc.getvalue(), mime, clave_doc))
            st.caption("Verifica los datos contra el documento original.")
        except Exception:
            st.error("No pude leer el documento. Revisa la clave, el internet o el archivo.")
