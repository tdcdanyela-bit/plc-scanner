import json
import os
import re
import urllib.parse
from datetime import datetime
import streamlit as st
from PIL import Image
from google import genai
from fpdf import FPDF

st.set_page_config(page_title="PLC SCAN", page_icon="⚡", layout="centered")

st.markdown("""
    <style>
    .stApp::before {
        content: "DJH";
        position: fixed;
        top: 55%;
        left: 58%;
        transform: translate(-50%, -50%) rotate(-25deg);
        font-size: clamp(180px, 24vw, 340px);
        font-weight: 900;
        color: rgba(56, 189, 248, 0.12);
        letter-spacing: 25px;
        pointer-events: none;
        z-index: 0;
        white-space: nowrap;
    }
    @media (max-width: 768px) {
        .stApp::before {
            left: 50%;
            font-size: 150px;
        }
    }
    </style>

    <div style="background: linear-gradient(135deg, #0369A1 0%, #1E3A8A 100%); padding: 22px; border-radius: 12px; border-left: 6px solid #38BDF8; box-shadow: 0 4px 15px rgba(0,0,0,0.3); margin-bottom: 20px;">
        <h1 style="color: #FFFFFF; margin: 0; font-size: 32px; letter-spacing: 2px;">⚡ PLC SCAN</h1>
        <p style="color: #E0F2FE; margin: 6px 0 0 0; font-size: 15px;">Sistema Inteligente de Identificación, Pinout y Documentación Industrial — DJH</p>
    </div>
""", unsafe_allow_html=True)

if "ultimo_resultado" not in st.session_state:
    st.session_state.ultimo_resultado = None
if "es_verificado" not in st.session_state:
    st.session_state.es_verificado = False
if "clave_real" not in st.session_state:
    st.session_state.clave_real = None
if "diagnostico_leds" not in st.session_state:
    st.session_state.diagnostico_leds = None

def cargar_db():
    with open("plcs.json", "r", encoding="utf-8") as f:
        return json.load(f)

def guardar_en_db(codigo, datos_plc):
    db = cargar_db()
    db[codigo] = datos_plc
    with open("plcs.json", "w", encoding="utf-8") as f:
        json.dump(db, f, indent=2, ensure_ascii=False)

def crear_ficha_pdf(codigo, datos, verificado):
    pdf = FPDF()
    pdf.add_page()
    def limpiar(texto):
        return str(texto).encode('latin-1', 'replace').decode('latin-1')
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, limpiar("FICHA TECNICA DE PLC INDUSTRIAL - DJH"), ln=True, align="C")
    pdf.set_font("Helvetica", "I", 10)
    fecha = datetime.now().strftime("%d/%m/%Y %H:%M")
    estado = "Verificado en Catalogo Local" if verificado else "Identificado mediante Vision IA"
    pdf.cell(0, 6, limpiar(f"Generado: {fecha} | Estado: {estado}"), ln=True, align="C")
    pdf.ln(8)
    secciones = [
        ("Codigo / Numero de Parte", codigo),
        ("Marca", datos.get("marca", "N/A")),
        ("Modelo", datos.get("modelo", "N/A")),
        ("Alimentacion Electrica (PRECAUCION)", datos.get("alimentacion", "N/A")),
        ("Software de Programacion", datos.get("software", "N/A")),
        ("Interfaz y Cableado PC-PLC", datos.get("interfaz", "N/A")),
        ("Distribucion de Borneras (Pinout)", datos.get("pinout_texto", "N/A"))
    ]
    for titulo, contenido in secciones:
        pdf.set_font("Helvetica", "B", 11)
        pdf.set_fill_color(230, 235, 240)
        pdf.cell(0, 8, limpiar(f" {titulo}"), ln=True, fill=True)
        pdf.set_font("Helvetica", "", 10)
        pdf.multi_cell(0, 6, limpiar(contenido))
        pdf.ln(3)
    pdf.ln(5)
    pdf.set_font("Helvetica", "B", 9)
    pdf.multi_cell(0, 5, limpiar("NOTA DE SEGURIDAD: Verifique fisicamente la etiqueta de voltaje en el equipo antes de energizar."))
    return bytes(pdf.output())

DB_PLCS = cargar_db()

with st.sidebar:
    st.header("Configuración")
    api_key = st.text_input("Google AI API Key", type="password", help="Pega tu clave de Google AI Studio")
    st.markdown("---")
    st.write("**Marcas principales:**")
    st.caption("• Siemens\n• Allen-Bradley\n• Mitsubishi Electric\n• Omron\n• EGH Control & Automation")
    st.markdown("---")
    st.write(f"**Catálogo local ({len(DB_PLCS)} modelos):**")
    for code, info in DB_PLCS.items():
        st.caption(f"• {info['marca']} (`{code}`)")

def normalizar_codigo(texto):
    return re.sub(r'[^A-Z0-9]', '', texto.upper())

def analizar_imagen_plc(img_pil, key):
    client = genai.Client(api_key=key)
    prompt = """
    Eres un ingeniero experto en automatización industrial y PLCs.
    Analiza esta imagen de un PLC industrial.
    Devuelve ÚNICAMENTE un objeto JSON válido (sin bloques markdown ```json) con exactamente estas llaves:
    {
      "es_plc": true o false,
      "codigo_exacto": "Número de parte o catálogo exacto impreso. Si no se lee completo, pon el modelo principal visible (ej. S7-1500, FX5U-32MR, 1769-L16ER)",
      "marca": "Marca del PLC",
      "modelo": "Familia y modelo completo estimado o leído",
      "alimentacion": "Voltaje y tipo de alimentación típica de este modelo (ej. 24V DC o 120/240V AC)",
      "software": "Software oficial necesario para programarlo y versión recomendada",
      "interfaz": "Cable, protocolo y puerto físico necesario para conectarlo a la PC",
      "pinout_texto": "Descripción clara de sus borneras de alimentación, entradas (DI/AI) y salidas (DO/AO) según este modelo"
    }
    """
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=[img_pil, prompt]
    )
    texto_limpio = response.text.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    return json.loads(texto_limpio)

def obtener_diagnostico_leds(marca, modelo, codigo, key):
    client = genai.Client(api_key=key)
    prompt = f"""
    Actúa como especialista en mantenimiento industrial. Para el PLC {marca} {modelo} (código {codigo}), entrega una guía rápida y puntual en formato de viñetas cortas con:
    1. Significado de sus indicadores LED principales (RUN, STOP, ERROR/SF/FAULT, MAINT, etc.).
    2. Protocolos de comunicación soportados (ej. PROFINET, EtherNet/IP, Modbus RTU/TCP) e IP o parámetros seriales por defecto.
    3. 2 fallas comunes de puesta en marcha y cómo resolverlas rápido.
    """
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=[prompt]
    )
    return response.text.strip()
opcion = st.radio("Origen de la imagen:", ["Subir imagen", "Usar cámara"], horizontal=True)
if opcion == "Subir imagen":
    imagen_subida = st.file_uploader("Sube una fotografía del PLC", type=["jpg", "jpeg", "png", "webp"])
else:
    imagen_subida = st.camera_input("Enfoca el PLC y captura")

if imagen_subida is not None:
    img = Image.open(imagen_subida)
    st.image(img, caption="Vista previa", use_container_width=True)

    if st.button("🔍 Analizar PLC", type="primary", use_container_width=True):
        if not api_key:
            st.error("⚠️ Ingresa tu Google AI API Key en el menú de la izquierda para continuar.")
        else:
            with st.spinner("Identificando hardware, borneras y software..."):
                try:
                    resultado = analizar_imagen_plc(img, api_key)
                    st.session_state.diagnostico_leds = None
                    if not resultado.get("es_plc", False):
                        st.warning("La imagen no parece corresponder a un PLC industrial.")
                        st.session_state.ultimo_resultado = None
                    else:
                        codigo_leido = resultado.get("codigo_exacto", "MODELO_GENERICO")
                        codigo_norm = normalizar_codigo(codigo_leido)
                        plc_local = None
                        clave_real = None
                        for clave, datos in DB_PLCS.items():
                            if codigo_norm and normalizar_codigo(clave) == codigo_norm:
                                plc_local = datos
                                clave_real = clave
                                break
                        if plc_local:
                            st.session_state.ultimo_resultado = plc_local
                            st.session_state.es_verificado = True
                            st.session_state.clave_real = clave_real
                        else:
                            st.session_state.ultimo_resultado = resultado
                            st.session_state.es_verificado = False
                            st.session_state.clave_real = codigo_leido
                except Exception as e:
                    st.error(f"Error al procesar la imagen: {e}")

if st.session_state.ultimo_resultado is not None:
    datos_mostrar = st.session_state.ultimo_resultado
    es_verificado = st.session_state.es_verificado
    clave_real = st.session_state.clave_real

    st.markdown("---")
    if es_verificado:
        st.success(f"✅ **Equipo verificado en base local:** {datos_mostrar['marca']} — {datos_mostrar['modelo']} (`{clave_real}`)")
    else:
        st.success(f"✅ **Equipo identificado por visión IA:** {datos_mostrar['marca']} — {datos_mostrar['modelo']}")
        st.info(f"**Código detectado:** `{clave_real}`")

    st.warning(f"⚡ **Alimentación eléctrica:** {datos_mostrar['alimentacion']}")

    pdf_bytes = crear_ficha_pdf(clave_real, datos_mostrar, es_verificado)
    st.download_button(
        label="📄 Descargar Ficha Técnica Resumida (PDF)",
        data=pdf_bytes,
        file_name=f"Ficha_Tecnica_{normalizar_codigo(clave_real)}.pdf",
        mime="application/pdf",
        use_container_width=True
    )

    tab1, tab2, tab3, tab4 = st.tabs(["🔌 Pinout", "💻 Software", "🔗 Interfaz", "📄 Manual"])
    with tab1:
        st.subheader("Distribución de Borneras (Pinout)")
        st.write(datos_mostrar["pinout_texto"])
        if es_verificado and os.path.exists(datos_mostrar.get("pinout_img", "")):
            st.image(datos_mostrar["pinout_img"], caption="Diagrama de conexiones")
    with tab2:
        st.subheader("Entorno de Programación")
        st.write(datos_mostrar["software"])
    with tab3:
        st.subheader("Cableado e Interfaz PC-PLC")
        st.write(datos_mostrar["interfaz"])
    with tab4:
        st.subheader("Documentación y Manual Técnico")
        if es_verificado and os.path.exists(datos_mostrar.get("manual_pdf", "")):
            with open(datos_mostrar["manual_pdf"], "rb") as pdf_file:
                st.download_button(
                    label="📥 Descargar Manual Completo Guardado (PDF)",
                    data=pdf_file,
                    file_name=f"Manual_{clave_real}.pdf",
                    mime="application/pdf",
                    use_container_width=True
                )
        else:
            query_pdf = f"{datos_mostrar['marca']} {datos_mostrar['modelo']} {clave_real if clave_real != 'MODELO_GENERICO' else ''} manual filetype:pdf"
            params_pdf = urllib.parse.urlencode({"q": query_pdf})
            url_pdf_directo = "https://google.com?" + params_pdf

            st.write("Accede directamente a los documentos PDF indexados o al centro oficial de descargas del fabricante:")
            col1, col2 = st.columns(2)
            with col1:
                st.link_button("📄 Buscar Archivos PDF Directos", url_pdf_directo, use_container_width=True)

            marca_lower = datos_mostrar.get("marca", "").lower()
            portales_oficiales = {
                "siemens": ("Portal Siemens SIOS", "https://siemens.com"),
                "allen": ("Portal Rockwell Automation", "https://rockwellautomation.com"),
                "rockwell": ("Portal Rockwell Automation", "https://rockwellautomation.com"),
                "mitsubishi": ("Portal Mitsubishi Electric", "https://mitsubishielectric.com"),
                "omron": ("Portal Omron Industrial", "https://omron.com"),
                "egh": ("Sitio Oficial EGH México", "https://eghca.com.mx")
            }

            portal_nombre = "Portal Oficial del Fabricante"
            portal_url = "https://google.com?" + urllib.parse.urlencode({"q": f"{datos_mostrar['marca']} official manuals"})

            for clave_marca, (nombre, url) in portales_oficiales.items():
                if clave_marca in marca_lower:
                    portal_nombre = nombre
                    portal_url = url
                    break

            with col2:
                st.link_button(f"🏭 {portal_nombre}", portal_url, use_container_width=True)

        st.markdown("---")
        st.subheader("Consulta Rápida del Manual")
        if st.button("🚨 Ver Diagnóstico de LEDs y Fallas Comunes", use_container_width=True):
            if not api_key:
                st.error("⚠️ Ingresa tu Google AI API Key en la barra lateral para generar el diagnóstico.")
            else:
                with st.spinner("Consultando guía de diagnóstico del equipo..."):
                    try:
                        st.session_state.diagnostico_leds = obtener_diagnostico_leds(
                            datos_mostrar.get("marca", ""),
                            datos_mostrar.get("modelo", ""),
                            clave_real,
                            api_key
                        )
                    except Exception as e:
                        st.error(f"Error al consultar diagnóstico: {e}")

        if st.session_state.diagnostico_leds:
            st.info(st.session_state.diagnostico_leds)

    if not es_verificado:
        st.markdown("---")
        with st.expander("💾 ¿Deseas guardar este PLC en tu base de datos local?", expanded=True):
            st.write("Puedes editar cualquier dato antes de registrarlo en `plcs.json`:")
            nuevo_codigo = st.text_input("Número de parte / Código único:", value=clave_real)
            nueva_marca = st.text_input("Marca:", value=datos_mostrar.get("marca", ""))
            nuevo_modelo = st.text_input("Modelo:", value=datos_mostrar.get("modelo", ""))
            nueva_alim = st.text_input("Alimentación:", value=datos_mostrar.get("alimentacion", ""))
            nuevo_soft = st.text_input("Software:", value=datos_mostrar.get("software", ""))
            nueva_interfaz = st.text_input("Interfaz / Cable:", value=datos_mostrar.get("interfaz", ""))
            nuevo_pinout = st.text_area("Pinout (Borneras):", value=datos_mostrar.get("pinout_texto", ""))

            if st.button("➕ Guardar en catálogo local (plcs.json)", type="secondary", use_container_width=True):
                if nuevo_codigo.strip():
                    registro = {
                        "marca": nueva_marca.strip(),
                        "modelo": nuevo_modelo.strip(),
                        "alimentacion": nueva_alim.strip(),
                        "software": nueva_soft.strip(),
                        "interfaz": nueva_interfaz.strip(),
                        "pinout_texto": nuevo_pinout.strip(),
                        "pinout_img": f"assets/{normalizar_codigo(nuevo_codigo).lower()}_pinout.png",
                        "manual_pdf": f"assets/{normalizar_codigo(nuevo_codigo).lower()}_manual.pdf"
                    }
                    guardar_en_db(nuevo_codigo.strip(), registro)
                    st.session_state.es_verificado = True
                    st.session_state.clave_real = nuevo_codigo.strip()
                    st.session_state.ultimo_resultado = registro
                    st.rerun()
                else:
                    st.error("El código o número de parte no puede quedar vacío.")
