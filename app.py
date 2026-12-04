import streamlit as st
import pandas as pd
import smtplib
import ssl
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.image import MIMEImage
import base64
from datetime import datetime, timedelta
import requests
from io import BytesIO
from PIL import Image

# ============================================================
# CONFIGURACIÓN — LITIGATION
# ============================================================

URL_LOGO_GITHUB = "https://raw.githubusercontent.com/DataTeamCLG/Toggl-WorkFlow-Automation/main/emailclg.png"
URL_BANNER_GITHUB = "https://raw.githubusercontent.com/Iamnotmanolotaco/Inmigration-USCIS-Alerts-Automation/main/banner.png"

DAYS_BEFORE = 14
DAYS_AFTER = 150

# --- Logo ---
TAMANO_LOGO = 120
LOGO_WIDTH = 120
LOGO_MAX_BYTES = 15000

# --- Litigio ---
LITIGATION_RESPONSIBLE = "Kia Poma"
LITIGATION_TO = ["kia@communitylawgroup.com"]
LITIGATION_CC = [
    "litigationdepartment@communitylawgroup.com",
    # ⬇️ AGREGA AQUÍ EL RESTO DEL EQUIPO DE KIA
]

EXCLUDED_STATUSES = []

# ============================================================
# SECRETS — SMTP
# ============================================================

def get_smtp_config():
    try:
        smtp = st.secrets["smtp"]
        return {
            "server": smtp["server"],
            "port": int(smtp["port"]),
            "username": smtp["username"],
            "password": smtp["password"],
        }
    except Exception:
        return None

# ============================================================
# IMÁGENES (PNG con transparencia conservada)
# ============================================================

def get_image_from_github(url):
    try:
        r = requests.get(url, timeout=10)
        return r.content if r.status_code == 200 else None
    except Exception:
        return None


def optimizar_logo(logo_bytes, target_width=LOGO_WIDTH, max_bytes=LOGO_MAX_BYTES):
    if logo_bytes is None:
        return None, None
    try:
        original = Image.open(BytesIO(logo_bytes))
        if original.mode not in ('RGBA', 'LA'):
            original = original.convert('RGBA')

        w, h = original.size
        target_height = int(target_width * (h / w))
        img = original.resize((target_width, target_height), Image.Resampling.LANCZOS)

        out = BytesIO()
        img.save(out, format='PNG', optimize=True)
        data = out.getvalue()

        for width in (110, 100, 90, 80, 70, 60):
            if len(data) <= max_bytes:
                break
            th = int(width * (h / w))
            small = original.resize((width, th), Image.Resampling.LANCZOS)
            out = BytesIO()
            small.save(out, format='PNG', optimize=True)
            data = out.getvalue()

        return data, 'png'
    except Exception:
        return logo_bytes, 'png'


def get_logo_bytes():
    raw = get_image_from_github(URL_LOGO_GITHUB)
    if not raw:
        return None, None
    return optimizar_logo(raw, LOGO_WIDTH, LOGO_MAX_BYTES)


def get_banner_base64():
    b = get_image_from_github(URL_BANNER_GITHUB)
    if b:
        return f"data:image/png;base64,{base64.b64encode(b).decode('utf-8')}"
    return None

# ============================================================
# CÁLCULOS
# ============================================================

def calcular_dias_hasta_deadline(deadline, fecha_ref):
    if pd.isna(deadline) or deadline == "":
        return None
    try:
        if isinstance(deadline, (datetime, pd.Timestamp)):
            d = deadline.date()
        else:
            d = pd.to_datetime(deadline).date()
        return (d - fecha_ref).days
    except Exception:
        return None

def calcular_desktime(days_until):
    if days_until is None or pd.isna(days_until):
        return "UNKNOWN"
    return "LATE" if days_until < 0 else "ON TIME"

def is_rfe_case(status):
    if pd.isna(status):
        return False
    return "RFE" in str(status).strip().upper()

def is_excluded_status(status):
    if pd.isna(status):
        return False
    s = str(status).strip().upper()
    return any(ex.upper() in s for ex in EXCLUDED_STATUSES)

def is_satisfied(status):
    if pd.isna(status):
        return False
    return str(status).strip().upper() == "SATISFIED"

def get_days_style(days):
    if days <= 0:
        return "days-critical", f"{abs(days)} days overdue"
    elif days <= 2:
        return "days-critical", f"{days} days"
    elif days <= 5:
        return "days-warning", f"{days} days"
    else:
        return "days-info", f"{days} days"

def get_desktime_style(desktime):
    if desktime == "LATE":
        return "desk-late", "LATE"
    elif desktime == "ON TIME":
        return "desk-ontime", "ON TIME"
    else:
        return "desk-unknown", "UNKNOWN"

# ============================================================
# HTML DEL CORREO
# ============================================================

def generar_html_correo(cases, fecha_ref, logo_cid=None):
    is_rfe = cases['Case Status'].apply(is_rfe_case) if 'Case Status' in cases.columns else pd.Series([False]*len(cases), index=cases.index)
    is_exc = cases['Case Status'].apply(is_excluded_status) if 'Case Status' in cases.columns else pd.Series([False]*len(cases), index=cases.index)
    is_sat = cases['Deadline Status'].apply(is_satisfied) if 'Deadline Status' in cases.columns else pd.Series([False]*len(cases), index=cases.index)
    excluded_mask = is_rfe | is_exc | is_sat

    df = cases[~excluded_mask].copy()
    if len(df) == 0:
        return None

    df['Days_Until'] = df['Deadline'].apply(lambda x: calcular_dias_hasta_deadline(x, fecha_ref))
    df['Desktime'] = df['Days_Until'].apply(calcular_desktime)

    overdue = df[df['Days_Until'] < 0].sort_values('Days_Until')
    upcoming = df[df['Days_Until'] >= 0].sort_values('Days_Until')

    total = len(df)
    urgent = len(overdue)
    upcoming_count = len(upcoming)
    rfe_excluded = is_rfe.sum()
    satisfied_excluded = is_sat.sum()
    late_count = (df['Desktime'] == "LATE").sum()
    ontime_count = (df['Desktime'] == "ON TIME").sum()

    logo_html = ""
    if logo_cid:
        logo_html = f"""
        <div class="footer-logo">
            <img src="cid:{logo_cid}" alt="Community Law Group" width="{TAMANO_LOGO}"
                 style="width:{TAMANO_LOGO}px; height:auto; border:none; display:block; margin:0 auto;">
        </div>
        """

    html = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="UTF-8">
        <style>
            * {{ margin:0; padding:0; box-sizing:border-box; }}
            body {{ font-family:'Segoe UI',Arial,sans-serif; background:#e8eef2; padding:20px; }}
            .email-container {{ max-width:1100px; margin:0 auto; background:#fff; border-radius:12px; overflow:hidden; box-shadow:0 4px 20px rgba(0,0,0,0.1); }}
            .email-header {{ background:#f0f4f8; padding:28px 36px; border-bottom:2px solid #d0d8e4; }}
            .logo {{ font-size:28px; font-weight:700; color:#1a2a3a; }}
            .logo span {{ font-weight:400; color:#3a5a7a; }}
            .report-subtitle {{ font-size:15px; color:#3a5a7a; margin-top:6px; }}
            .greeting {{ background:#f8fafc; padding:24px 36px; border-bottom:1px solid #e2e8f0; }}
            .greeting h2 {{ font-size:20px; font-weight:600; color:#1a2a3a; margin-bottom:8px; }}
            .greeting p {{ font-size:14px; color:#4a6a8a; }}
            .urgent-alert {{ background:#c0392b; color:#fff; padding:16px 24px; margin:20px 36px 0 36px; border-radius:10px; display:flex; align-items:center; gap:15px; flex-wrap:wrap; }}
            .urgent-alert-icon {{ font-size:32px; font-weight:700; }}
            .urgent-alert-text {{ flex:1; }}
            .urgent-alert-text h3 {{ font-size:18px; font-weight:700; }}
            .urgent-count {{ background:rgba(255,255,255,0.25); padding:6px 16px; border-radius:30px; font-size:24px; font-weight:700; }}
            .report-info {{ padding:18px 36px; background:#fff; border-bottom:1px solid #e2e8f0; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px; margin-top:20px; }}
            .info-grid {{ display:flex; gap:28px; flex-wrap:wrap; }}
            .info-label {{ font-size:11px; font-weight:700; text-transform:uppercase; letter-spacing:0.8px; color:#6a7e9e; }}
            .info-value {{ font-size:14px; font-weight:500; color:#1a2a3a; }}
            .recipient-badge {{ background:#1a3a5c; color:#fff; padding:6px 16px; border-radius:30px; font-size:13px; font-weight:600; }}
            .stats-title {{ padding:20px 36px 0 36px; }}
            .stats-title h3 {{ font-size:16px; font-weight:600; color:#1a2a3a; border-bottom:2px solid #e2e8f0; padding-bottom:8px; }}
            .stats-container {{ padding:0 36px 28px 36px; }}
            .stats-grid {{ display:flex; gap:20px; flex-wrap:wrap; }}
            .stat-card {{ background:#f8fafc; padding:22px 28px; border-radius:12px; border:1px solid #e2e8f0; min-width:160px; }}
            .stat-number {{ font-size:36px; font-weight:700; }}
            .stat-label {{ font-size:12px; font-weight:600; color:#6a7e9e; text-transform:uppercase; }}
            .text-urgent {{ color:#c0392b; }}
            .text-warning {{ color:#e67e22; }}
            .text-late {{ color:#c0392b; }}
            .text-ontime {{ color:#1e8449; }}
            .table-section {{ margin:28px 36px; }}
            .section-header {{ border-bottom:2px solid #e2e8f0; padding-bottom:10px; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; }}
            .section-title {{ font-size:17px; font-weight:700; color:#1a2a3a; }}
            .section-badge {{ background:#e8eef2; color:#3a5a7a; padding:4px 12px; border-radius:20px; font-size:12px; font-weight:600; }}
            .data-table {{ width:100%; border-collapse:collapse; font-size:13px; border:1px solid #e2e8f0; border-radius:10px; overflow:hidden; }}
            .data-table th {{ background:#f0f4f8; color:#1a2a3a; font-weight:700; padding:12px 14px; text-align:left; border-bottom:2px solid #e2e8f0; }}
            .data-table td {{ padding:12px 14px; border-bottom:1px solid #eef2f6; color:#2a3a4a; }}
            .data-table tr:last-child td {{ border-bottom:none; }}
            .days-critical {{ color:#c0392b; background:#fee2e2; padding:4px 12px; border-radius:20px; font-weight:700; }}
            .days-warning {{ color:#92400e; background:#fef3c7; padding:4px 12px; border-radius:20px; font-weight:700; }}
            .days-info {{ color:#1e40af; background:#dbeafe; padding:4px 12px; border-radius:20px; font-weight:700; }}
            .desk-late {{ color:#c0392b; background:#fee2e2; padding:4px 12px; border-radius:20px; font-weight:700; }}
            .desk-ontime {{ color:#1e8449; background:#d1fae5; padding:4px 12px; border-radius:20px; font-weight:700; }}
            .desk-unknown {{ color:#6a7e9e; background:#e8eef2; padding:4px 12px; border-radius:20px; font-weight:700; }}
            .rfe-note {{ background:#fef3c7; border-left:4px solid #e67e22; padding:12px 20px; margin:20px 36px; border-radius:8px; font-size:12px; color:#92400e; }}
            .email-footer {{ background:#f0f4f8; padding:20px 36px; border-top:1px solid #e2e8f0; text-align:center; margin-top:20px; }}
            .footer-text {{ font-size:11px; color:#6a7e9e; margin-bottom:5px; }}
            .footer-note {{ font-size:10px; color:#8a9eb8; }}
            .footer-logo {{ margin:10px 0 8px 0; text-align:center; }}
            .footer-logo img {{ width:{TAMANO_LOGO}px !important; height:auto !important; max-width:{TAMANO_LOGO}px !important; border:none !important; display:block !important; margin:0 auto !important; }}
        </style>
    </head>
    <body>
        <div class="email-container">
            <div class="email-header">
                <div class="logo">LITIGATION TEAM <span>ALERTING SYSTEM</span></div>
                <div class="report-subtitle">Deadline and Case Management System</div>
            </div>
            <div class="greeting">
                <h2>Hello, {LITIGATION_RESPONSIBLE}</h2>
                <p>Below are the litigation cases that require attention. Please review the information and take necessary actions.</p>
            </div>
    """

    if urgent > 0:
        html += f"""
            <div class="urgent-alert">
                <div class="urgent-alert-icon">⚠️</div>
                <div class="urgent-alert-text">
                    <h3>PRIORITY ATTENTION REQUIRED</h3>
                    <p>There {'is' if urgent == 1 else 'are'} {urgent} case(s) that have passed their deadline.</p>
                </div>
                <div class="urgent-count">{urgent}</div>
            </div>
        """

    html += f"""
            <div class="report-info">
                <div class="info-grid">
                    <div class="info-item">
                        <span class="info-label">DATE</span>
                        <span class="info-value">{fecha_ref.strftime('%m/%d/%Y')}</span>
                    </div>
                    <div class="info-item">
                        <span class="info-label">ALERT PERIOD</span>
                        <span class="info-value">Next {DAYS_BEFORE} days</span>
                    </div>
                </div>
                <div class="recipient-badge">Responsible: {LITIGATION_RESPONSIBLE}</div>
            </div>
            <div class="stats-title"><h3>Case Summary</h3></div>
            <div class="stats-container">
                <div class="stats-grid">
                    <div class="stat-card">
                        <div class="stat-number"><strong>{total}</strong></div>
                        <div class="stat-label">Total Cases</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-number"><strong class="text-late">{late_count}</strong></div>
                        <div class="stat-label">Desktime: Late</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-number"><strong class="text-ontime">{ontime_count}</strong></div>
                        <div class="stat-label">Desktime: On Time</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-number"><strong class="text-warning">{upcoming_count}</strong></div>
                        <div class="stat-label">Upcoming Deadline</div>
                    </div>
                </div>
            </div>
    """

    if len(overdue) > 0:
        html += f"""
            <div class="table-section">
                <div class="section-header">
                    <div class="section-title">OVERDUE CASES</div>
                    <div class="section-badge">{len(overdue)} cases</div>
                </div>
                <table class="data-table">
                    <thead><tr>
                        <th>Case #</th><th>Case Type</th><th>Case Status</th>
                        <th>Deadline</th><th>Days</th><th>Desktime</th><th>Office</th>
                    </tr></thead>
                    <tbody>
        """
        for _, row in overdue.iterrows():
            style_class, days_text = get_days_style(row['Days_Until'])
            desk_class, desk_text = get_desktime_style(row['Desktime'])
            html += f"""
                <tr>
                    <td><strong>{row.get('Case Number','N/A')}</strong></td>
                    <td>{row.get('Case Type','N/A')}</td>
                    <td>{row.get('Case Status','N/A')}</td>
                    <td>{row.get('Deadline','N/A')}</td>
                    <td><span class="{style_class}">{days_text}</span></td>
                    <td><span class="{desk_class}">{desk_text}</span></td>
                    <td>{row.get('Office Name','N/A')}</td>
                </tr>
            """
        html += "</tbody></table></div>"

    if len(upcoming) > 0:
        html += f"""
            <div class="table-section">
                <div class="section-header">
                    <div class="section-title">UPCOMING DEADLINE CASES</div>
                    <div class="section-badge">{len(upcoming)} cases</div>
                </div>
                <table class="data-table">
                    <thead><tr>
                        <th>Case #</th><th>Case Type</th><th>Case Status</th>
                        <th>Deadline</th><th>Days</th><th>Desktime</th><th>Office</th>
                    </tr></thead>
                    <tbody>
        """
        for _, row in upcoming.iterrows():
            style_class, days_text = get_days_style(row['Days_Until'])
            desk_class, desk_text = get_desktime_style(row['Desktime'])
            html += f"""
                <tr>
                    <td><strong>{row.get('Case Number','N/A')}</strong></td>
                    <td>{row.get('Case Type','N/A')}</td>
                    <td>{row.get('Case Status','N/A')}</td>
                    <td>{row.get('Deadline','N/A')}</td>
                    <td><span class="{style_class}">{days_text}</span></td>
                    <td><span class="{desk_class}">{desk_text}</span></td>
                    <td>{row.get('Office Name','N/A')}</td>
                </tr>
            """
        html += "</tbody></table></div>"

    if rfe_excluded > 0:
        html += f"""
            <div class="rfe-note">
                ℹ️ <strong>Note:</strong> {rfe_excluded} case(s) with RFE status have been excluded from this report.
            </div>
        """

    if satisfied_excluded > 0:
        html += f"""
            <div class="rfe-note" style="background:#d1fae5; border-left-color:#1e8449; color:#145a32;">
                ✅ <strong>Note:</strong> {satisfied_excluded} case(s) with Deadline Status = SATISFIED have been excluded from this report (already managed).
            </div>
        """

    html += f"""
            <div class="email-footer">
                <div class="footer-text">Litigation Team Alerting System - Automatically generated</div>
                {logo_html}
                <div class="footer-note">© {fecha_ref.year} Community Law Group · All rights reserved</div>
            </div>
        </div>
    </body>
    </html>
    """
    return html

# ============================================================
# ENVÍO SMTP (logo PNG con transparencia + base64)
# ============================================================

def enviar_correo_smtp(smtp_cfg, to_emails, cc_emails, subject, html_body, logo_bytes=None, logo_mime='png'):
    try:
        msg = MIMEMultipart('related')
        msg['Subject'] = subject
        msg['From'] = smtp_cfg["username"]
        msg['To'] = ", ".join(to_emails)
        if cc_emails:
            msg['CC'] = ", ".join(cc_emails)
        msg['X-Priority'] = '1'

        msg_alt = MIMEMultipart('alternative')
        msg_alt.attach(MIMEText(html_body, 'html', 'utf-8'))
        msg.attach(msg_alt)

        if logo_bytes:
            try:
                cid = "company_logo_cid"
                img = MIMEImage(logo_bytes)
                img.add_header('Content-ID', f'<{cid}>')
                img.add_header('Content-Disposition', 'inline', filename=f'logo.{logo_mime}')
                img.add_header('X-Attachment-Id', cid)
                img.add_header('Content-Transfer-Encoding', 'base64')
                msg.attach(img)
            except Exception as e:
                print(f"Error adjuntando logo: {e}")

        context = ssl.create_default_context()
        with smtplib.SMTP(smtp_cfg["server"], smtp_cfg["port"]) as server:
            server.starttls(context=context)
            server.login(smtp_cfg["username"], smtp_cfg["password"])
            server.sendmail(smtp_cfg["username"], to_emails + (cc_emails or []), msg.as_string())
        return True, "Correo enviado exitosamente"
    except Exception as e:
        return False, f"Error al enviar: {str(e)}"

# ============================================================
# PROCESAMIENTO PRINCIPAL
# ============================================================

def procesar_alertas(df, fecha_ref, smtp_cfg, test_email=None, enviar_reales=False):
    resultados, errores = [], []

    if 'Deadline' not in df.columns:
        return [], ["❌ Error: La columna 'Deadline' no existe en el archivo"]

    df = df.copy()
    df['Days_Until'] = df['Deadline'].apply(lambda x: calcular_dias_hasta_deadline(x, fecha_ref))

    # Excluir SATISFIED (ya gestionados) antes de filtrar por ventana
    if 'Deadline Status' in df.columns:
        df = df[~df['Deadline Status'].apply(is_satisfied)]

    mask_upcoming = (df['Days_Until'] >= 0) & (df['Days_Until'] <= DAYS_BEFORE)
    mask_overdue = (df['Days_Until'] < 0) & (df['Days_Until'] >= -DAYS_AFTER)
    df_alerts = df[mask_upcoming | mask_overdue].copy()

    if len(df_alerts) == 0:
        return [], ["⚠️ No hay casos que requieran alerta en el período seleccionado"]

    logo_bytes, logo_mime = get_logo_bytes()
    logo_cid = "company_logo_cid" if logo_bytes else None

    html_body = generar_html_correo(df_alerts, fecha_ref, logo_cid)
    if html_body is None:
        return [], ["⚠️ Todos los casos son RFE / SATISFIED / excluidos - no se generó correo"]

    if test_email:
        to_email = [test_email]
        cc_email = []
        subject = f"[TEST] LITIGATION - Case Deadline Report - {fecha_ref.strftime('%m/%d/%Y')}"
    else:
        to_email = LITIGATION_TO
        cc_email = LITIGATION_CC
        subject = f"LITIGATION - Case Deadline Report - {fecha_ref.strftime('%m/%d/%Y')}"

    if enviar_reales and smtp_cfg:
        ok, msg = enviar_correo_smtp(
            smtp_cfg, to_email, cc_email, subject, html_body,
            logo_bytes, logo_mime
        )
        if ok:
            resultados.append(f"✅ Enviado a {', '.join(to_email)} (CC: {', '.join(cc_email) if cc_email else '—'})")
        else:
            errores.append(f"❌ {msg}")
    else:
        resultados.append("📄 Correo listo (modo simulación)")
        with open("preview_litigation.html", 'w', encoding='utf-8') as f:
            f.write(html_body)
        resultados.append("   📄 Preview guardado: preview_litigation.html")

    return resultados, errores

# ============================================================
# STREAMLIT UI
# ============================================================

st.set_page_config(page_title="Litigation Alert System", page_icon="⚖️", layout="wide", initial_sidebar_state="expanded")

banner_b64 = get_banner_base64()
if banner_b64:
    st.markdown(f'<div style="border-radius:14px; overflow:hidden; margin-bottom:20px;"><img src="{banner_b64}" style="width:100%; height:auto; display:block;"></div>', unsafe_allow_html=True)
else:
    st.title("⚖️ LITIGATION TEAM")
    st.caption("Deadline and Case Management System")

smtp_cfg = get_smtp_config()
smtp_configured = smtp_cfg is not None

with st.sidebar:
    st.header("⚖️ LITIGATION")
    st.caption("ALERT SYSTEM")
    st.divider()

    st.subheader("📧 Correo")
    if smtp_configured:
        st.success("✅ SMTP configurado")
    else:
        st.warning("⚠️ SMTP no configurado en secrets.\n\nConfigura `[smtp]` con server, port, username y password.")

    st.divider()

    st.subheader("📁 Datos")
    uploaded = st.file_uploader("Archivo Excel", type=['xlsx','xls'])

    st.subheader("⚙️ Fecha")
    fecha_ref = st.date_input("Fecha de referencia", value=datetime.now().date())

    st.divider()

    st.subheader("🔬 Modo prueba")
    test_mode = st.checkbox("Activar modo prueba")
    test_email = st.text_input("Correo de prueba", placeholder="test@email.com") if test_mode else None

    st.divider()

    col1, col2 = st.columns(2)
    with col1:
        enviar_reales = st.button("📨 Enviar", type="primary", use_container_width=True)
    with col2:
        simular = st.button("📄 Simular", use_container_width=True)

    st.divider()
    st.caption("🔒 TLS seguro · Sin almacenamiento")

# ============================================================
# ÁREA PRINCIPAL
# ============================================================

if uploaded is not None:
    df = pd.read_excel(uploaded)

    st.subheader("📊 Resumen de datos")

    c1, c2, c3, c4, c5 = st.columns(5)
    with c1:
        st.metric("Registros", len(df))

    if 'Case Status' in df.columns:
        rfe_count = df['Case Status'].astype(str).str.upper().str.contains('RFE', na=False).sum()
        with c2:
            st.metric("RFE", rfe_count)

    if 'Deadline Status' in df.columns:
        sat_count = df['Deadline Status'].apply(is_satisfied).sum()
        with c3:
            st.metric("Satisfied", sat_count)

    if 'Deadline' in df.columns:
        df_temp = df.copy()
        if 'Deadline Status' in df_temp.columns:
            df_temp = df_temp[~df_temp['Deadline Status'].apply(is_satisfied)]
        df_temp['Days_Until'] = df_temp['Deadline'].apply(lambda x: calcular_dias_hasta_deadline(x, fecha_ref))
        late = ((df_temp['Days_Until'] < 0) & (df_temp['Days_Until'] >= -DAYS_AFTER)).sum()
        with c4:
            st.metric("Late", late)
        ontime = ((df_temp['Days_Until'] >= 0) & (df_temp['Days_Until'] <= DAYS_BEFORE)).sum()
        with c5:
            st.metric("On Time", ontime)

    with st.expander("👁️ Vista previa de datos"):
        st.dataframe(df.head(10), use_container_width=True)

    if enviar_reales or simular:
        if enviar_reales and not smtp_configured:
            st.error("⚠️ No hay credenciales SMTP en secrets. Configura `[smtp]` con server, port, username y password.")
        else:
            with st.spinner("⏳ Procesando alertas..."):
                resultados, errores = procesar_alertas(
                    df, fecha_ref, smtp_cfg,
                    test_email, enviar_reales
                )

            st.divider()
            st.subheader("📋 Resultados")

            for err in errores:
                st.error(err)
            for res in resultados:
                if res.startswith("✅"):
                    st.success(res)
                elif res.startswith("❌"):
                    st.error(res)
                else:
                    st.info(res)

            if enviar_reales and not errores:
                st.balloons()
                st.success("🎉 Proceso completado")

else:
    st.info("📂 Carga tu archivo Excel de Litigio en la barra lateral para comenzar.")

st.divider()
st.caption(f"Litigation Alert System · Data & Efficiency Team · © {datetime.now().year} Community Law Group")
