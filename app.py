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

URL_LOGO_GITHUB = "https://raw.githubusercontent.com/Iamnotmanolotaco/Inmigration-USCIS-Alerts-Automation/main/clgimage.png"
URL_BANNER_GITHUB = "https://raw.githubusercontent.com/Iamnotmanolotaco/Inmigration-USCIS-Alerts-Automation/main/banner.png"

DAYS_BEFORE = 14
DAYS_AFTER = 150
LOGO_WIDTH = 180

# --- Litigio ---
LITIGATION_RESPONSIBLE = "Kia Poma"
LITIGATION_TO = ["kia@communitylawgroup.com"]
LITIGATION_CC = [
    "litigationdepartment@communitylawgroup.com",
    # ⬇️ AGREGA AQUÍ EL RESTO DEL EQUIPO DE KIA
]

EXCLUDED_STATUSES = []

# ============================================================
# SECRETS — SMTP (server, port, username, password)
# ============================================================
# .streamlit/secrets.toml:
#   [smtp]
#   server = "smtp.office365.com"
#   port = 587
#   username = "..."
#   password = "..."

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
# IMÁGENES
# ============================================================

def get_image_from_github(url):
    try:
        r = requests.get(url, timeout=10)
        return r.content if r.status_code == 200 else None
    except Exception:
        return None

def resize_logo(logo_bytes, target_width=LOGO_WIDTH):
    try:
        if logo_bytes is None:
            return None
        img = Image.open(BytesIO(logo_bytes))
        w, h = img.size
        target_height = int(target_width * (h / w))
        img = img.resize((target_width, target_height), Image.Resampling.LANCZOS)
        out = BytesIO()
        img.save(out, format='PNG', quality=95, optimize=True)
        return out.getvalue()
    except Exception:
        return logo_bytes

def get_logo_bytes():
    b = get_image_from_github(URL_LOGO_GITHUB)
    return resize_logo(b, LOGO_WIDTH) if b else None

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
    excluded_mask = is_rfe | is_exc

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
    late_count = (df['Desktime'] == "LATE").sum()
    ontime_count = (df['Desktime'] == "ON TIME").sum()

    logo_html = ""
    if logo_cid:
        logo_html = f"""
        <div class="footer-logo">
            <img src="cid:{logo_cid}" alt="Community Law Group" width="{LOGO_WIDTH}"
                 style="width:{LOGO_WIDTH}px; height:auto; border:none; display:block; margin:0 auto;">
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
            .footer-logo img {{ width:{LOGO_WIDTH}px !important; height:auto !important; max-width:{LOGO_WIDTH}px !important; border:none !important; display:block !important; margin:0 auto !important; }}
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
# ENVÍO SMTP
# ============================================================

def enviar_correo_smtp(smtp_cfg, to_emails, cc_emails, subject, html_body, logo_bytes=None):
    try:
        msg = MIMEMultipart('related')
        msg['Subject'] = subject
        msg['From'] = smtp_cfg["username"]
        msg['To'] = ", ".join(to_emails)
        if cc_emails:
            msg['CC'] = ", ".join(cc_emails)
        msg['X-Priority'] = '1'

        msg.attach(MIMEText(html_body, 'html'))

        if logo_bytes:
            try:
                cid = "company_logo_cid"
                img = MIMEImage(logo_bytes)
                img.add_header('Content-ID', f'<{cid}>')
                img.add_header('Content-Disposition', 'inline', filename='logo.png')
                img.add_header('X-Attachment-Id', cid)
                msg.attach(img)
            except Exception as e:
                print(f"⚠️ Error adjuntando logo: {e}")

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

    mask_upcoming = (df['Days_Until'] >= 0) & (df['Days_Until'] <= DAYS_BEFORE)
    mask_overdue = (df['Days_Until'] < 0) & (df['Days_Until'] >= -DAYS_AFTER)
    df_alerts = df[mask_upcoming | mask_overdue].copy()

    if len(df_alerts) == 0:
        return [], ["⚠️ No hay casos que requieran alerta en el período seleccionado"]

    logo_bytes = get_logo_bytes()
    logo_cid = "company_logo_cid" if logo_bytes else None

    html_body = generar_html_correo(df_alerts, fecha_ref, logo_cid)
    if html_body is None:
        return [], ["⚠️ Todos los casos son RFE / excluidos - no se generó correo"]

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
            smtp_cfg, to_email, cc_email, subject, html_body, logo_bytes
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
# PALETA DE COLORES
# ============================================================

def get_colors(dark=False):
    if dark:
        return {
            "bg":"#0a0e14","card_bg":"#161a22","card_border":"#2a303a",
            "text_primary":"#e8edf2","text_secondary":"#8a9bb0","text_dark":"#f0f4f8",
            "text_sidebar":"#ffffff","sidebar_grad1":"#0d1117","sidebar_grad2":"#161a22",
            "blue":"#4a8bc2","blue_dark":"#2a5a7a","red":"#e74c3c","red_dark":"#a93226",
            "yellow":"#f1c40f","yellow_dark":"#b7950b","green":"#2ecc71","green_dark":"#1a7a42",
            "purple":"#8e44ad","orange":"#e67e22","teal":"#1abc9c",
            "urgent":"#e74c3c","warning":"#f39c12","success":"#2ecc71","info":"#3498db",
            "header_bg":"#0d1117","banner_grad1":"#1a2744","banner_grad2":"#2a4a6a",
            "metric_bg":"#1c2430","shadow":"rgba(0,0,0,0.6)"
        }
    return {
        "bg":"#e8edf2","card_bg":"#ffffff","card_border":"#c8d0d8",
        "text_primary":"#1a2a3a","text_secondary":"#4a5a6a","text_dark":"#0d1a2a",
        "text_sidebar":"#1a2a3a","sidebar_grad1":"#e8edf2","sidebar_grad2":"#d5dde6",
        "blue":"#1a4a7a","blue_dark":"#0d2a4a","red":"#c0392b","red_dark":"#922b21",
        "yellow":"#d4ac0d","yellow_dark":"#9a7d0a","green":"#1e8449","green_dark":"#145a32",
        "purple":"#6c3483","orange":"#ca6f1e","teal":"#148f77",
        "urgent":"#c0392b","warning":"#e67e22","success":"#27ae60","info":"#1e40af",
        "header_bg":"#f0f4f8","banner_grad1":"#1a3a5c","banner_grad2":"#4a7c9c",
        "metric_bg":"#eef2f6","shadow":"rgba(0,0,0,0.1)"
    }

# ============================================================
# STREAMLIT UI
# ============================================================

st.set_page_config(page_title="Litigation Alert System", page_icon="⚖️", layout="wide", initial_sidebar_state="expanded")

if 'dark_mode' not in st.session_state:
    st.session_state.dark_mode = False

def inject_css(c, dark=False):
    st.markdown(f"""
    <style>
        :root {{ color-scheme: {'dark' if dark else 'light'}; }}

        #MainMenu {{ visibility:hidden; }}
        footer {{ visibility:hidden; }}

        .stApp,
        [data-testid="stAppViewContainer"],
        [data-testid="stHeader"],
        [data-testid="stToolbar"],
        [data-testid="stDecoration"],
        [data-testid="stStatusWidget"] {{
            background-color: {c['bg']} !important;
            color: {c['text_primary']} !important;
        }}

        [data-testid="stSidebar"],
        [data-testid="stSidebarContent"],
        section[data-testid="stSidebar"] {{
            background: linear-gradient(180deg, {c['sidebar_grad1']}, {c['sidebar_grad2']}) !important;
            border-right: 2px solid {c['blue']} !important;
        }}

        .stApp p, .stApp span, .stApp label, .stApp div,
        [data-testid="stMarkdownContainer"],
        [data-testid="stMarkdownContainer"] p,
        [data-testid="stMarkdownContainer"] span,
        [data-testid="stMarkdownContainer"] li,
        [data-testid="stWidgetLabel"],
        [data-testid="stWidgetLabel"] p {{
            color: {c['text_primary']} !important;
        }}

        section[data-testid="stSidebar"] p,
        section[data-testid="stSidebar"] span,
        section[data-testid="stSidebar"] label,
        section[data-testid="stSidebar"] div,
        section[data-testid="stSidebar"] .stMarkdown p {{
            color: {c['text_sidebar']} !important;
        }}

        .stTextInput input,
        .stDateInput input,
        .stNumberInput input,
        [data-testid="stTextInput"] input,
        [data-testid="stDateInput"] input {{
            background-color: {c['card_bg']} !important;
            color: {c['text_primary']} !important;
            border: 1px solid {c['card_border']} !important;
            border-radius: 8px !important;
            padding: 10px 14px !important;
            font-size: 14px !important;
        }}

        section[data-testid="stSidebar"] .stTextInput input,
        section[data-testid="stSidebar"] .stDateInput input {{
            color: {c['text_sidebar']} !important;
        }}

        [data-testid="stFileUploader"],
        [data-testid="stFileUploader"] section,
        [data-testid="stFileUploader"] div {{
            background-color: {c['card_bg']} !important;
            color: {c['text_primary']} !important;
            border-color: {c['card_border']} !important;
        }}

        [data-testid="stFileUploader"] button {{
            background-color: {c['card_bg']} !important;
            color: {c['text_primary']} !important;
            border: 1px solid {c['card_border']} !important;
            border-radius: 8px !important;
        }}

        [data-testid="stExpander"] {{
            background-color: {c['card_bg']} !important;
            border: 1px solid {c['card_border']} !important;
            border-radius: 10px !important;
        }}
        [data-testid="stExpander"] summary,
        [data-testid="stExpander"] summary span,
        [data-testid="stExpander"] p {{
            color: {c['text_primary']} !important;
        }}

        [data-testid="stDataFrame"],
        [data-testid="stDataFrame"] div {{
            background-color: {c['card_bg']} !important;
            color: {c['text_primary']} !important;
        }}

        [data-testid="stCheckbox"] label span,
        [data-testid="stToggle"] label span {{
            color: {c['text_sidebar']} !important;
        }}

        .stButton > button {{
            border-radius: 10px !important;
            font-weight: 700 !important;
            border: none !important;
            padding: 10px 16px !important;
        }}
        .stButton > button[kind="primary"] {{
            background: linear-gradient(135deg, {c['blue']}, {c['purple']}) !important;
            color: #fff !important;
        }}
        .stButton > button[kind="secondary"] {{
            background: rgba(255,255,255,0.10) !important;
            color: {c['text_sidebar']} !important;
            border: 1px solid rgba(255,255,255,0.15) !important;
        }}

        [data-testid="stAlert"] {{
            background-color: {c['card_bg']} !important;
            color: {c['text_primary']} !important;
            border-radius: 8px !important;
        }}

        .stSpinner > div {{ border-color: {c['blue']} !important; }}

        @keyframes fadeInUp {{ from {{opacity:0; transform:translateY(20px);}} to {{opacity:1; transform:translateY(0);}} }}

        .sidebar-title {{ text-align:center; padding:16px 0 12px 0; border-bottom:2px solid {c['blue']}; margin-bottom:16px; }}
        .sidebar-title .main {{ font-weight:800; color:{c['text_sidebar']}; font-size:24px; }}
        .sidebar-title .sub {{ font-size:12px; color:{c['text_secondary']}; letter-spacing:1.5px; font-weight:600; }}
        .sidebar-section {{ background:rgba(128,128,128,0.10); border-radius:10px; padding:12px 16px; margin-bottom:12px; border:1px solid rgba(128,128,128,0.15); }}
        .sidebar-section .icon {{ font-size:18px; margin-right:8px; }}
        .sidebar-section .label {{ font-weight:700; color:{c['text_sidebar']}; font-size:14px; }}
        .sidebar-section .desc {{ font-size:12px; color:{c['text_secondary']}; margin-top:2px; }}

        .metric-container {{ border-radius:12px; padding:18px 16px; text-align:center; border:2px solid {c['card_border']}; background:{c['metric_bg']}; min-height:100px; display:flex; flex-direction:column; justify-content:center; animation:fadeInUp 0.5s ease-out; }}
        .metric-container:hover {{ transform:translateY(-4px); box-shadow:0 6px 20px {c['shadow']}; }}
        .metric-value {{ font-size:38px; font-weight:800; line-height:1.2; }}
        .metric-label {{ font-size:14px; font-weight:700; text-transform:uppercase; letter-spacing:0.8px; margin-top:4px; }}
        .metric-red .metric-value {{ color:{c['red']}; }} .metric-red .metric-label {{ color:{c['red_dark']}; }} .metric-red {{ border-color:{c['red']}; }}
        .metric-yellow .metric-value {{ color:{c['yellow_dark']}; }} .metric-yellow .metric-label {{ color:{c['yellow_dark']}; }} .metric-yellow {{ border-color:{c['yellow']}; }}
        .metric-green .metric-value {{ color:{c['green']}; }} .metric-green .metric-label {{ color:{c['green_dark']}; }} .metric-green {{ border-color:{c['green']}; }}
        .metric-blue .metric-value {{ color:{c['blue']}; }} .metric-blue .metric-label {{ color:{c['blue_dark']}; }} .metric-blue {{ border-color:{c['blue']}; }}
        .metric-purple .metric-value {{ color:{c['purple']}; }} .metric-purple .metric-label {{ color:{c['purple']}; }} .metric-purple {{ border-color:{c['purple']}; }}

        .result-success {{ background:rgba(46,204,113,0.10); border-left:6px solid {c['green']}; padding:14px 18px; border-radius:6px; margin:6px 0; color:{c['text_primary']}; font-size:15px; }}
        .result-error {{ background:rgba(231,76,60,0.10); border-left:6px solid {c['red']}; padding:14px 18px; border-radius:6px; margin:6px 0; color:{c['text_primary']}; font-size:15px; }}
        .result-info {{ background:rgba(52,152,219,0.10); border-left:6px solid {c['info']}; padding:14px 18px; border-radius:6px; margin:6px 0; color:{c['text_primary']}; font-size:15px; }}

        .footer {{ text-align:center; padding:20px; color:{c['text_secondary']}; font-size:13px; border-top:2px solid {c['card_border']}; margin-top:30px; }}
        .banner-container {{ border-radius:14px; overflow:hidden; margin-bottom:25px; box-shadow:0 4px 20px {c['shadow']}; }}
    </style>
    """, unsafe_allow_html=True)

def render_banner(c):
    b64 = get_banner_base64()
    if b64:
        st.markdown(f'<div class="banner-container"><img src="{b64}" style="width:100%; height:auto; display:block;"></div>', unsafe_allow_html=True)
    else:
        st.markdown(f"""
        <div style="background:linear-gradient(135deg,{c['banner_grad1']},{c['banner_grad2']}); padding:40px 50px; border-radius:14px; margin-bottom:25px; box-shadow:0 6px 25px {c['shadow']};">
            <h1 style="color:white; font-size:34px; font-weight:800; margin:0;">⚖️ LITIGATION TEAM</h1>
            <p style="color:rgba(255,255,255,0.95); font-size:17px; margin:6px 0 0 0;">Deadline and Case Management System</p>
        </div>
        """, unsafe_allow_html=True)

colors = get_colors(st.session_state.dark_mode)
inject_css(colors, dark=st.session_state.dark_mode)
render_banner(colors)

# Credenciales desde secrets
smtp_cfg = get_smtp_config()
smtp_configured = smtp_cfg is not None

with st.sidebar:
    st.markdown(f"""
    <div class="sidebar-title">
        <div class="main">⚖️ LITIGATION</div>
        <div class="sub">ALERT SYSTEM</div>
    </div>
    """, unsafe_allow_html=True)

    st.markdown('<div class="sidebar-section"><span class="icon">🌙</span><span class="label">Modo oscuro</span></div>', unsafe_allow_html=True)
    dm = st.toggle("", value=st.session_state.dark_mode, label_visibility="collapsed")
    if dm != st.session_state.dark_mode:
        st.session_state.dark_mode = dm
        st.rerun()

    st.markdown('<div class="sidebar-section"><span class="icon">📧</span><span class="label">Correo</span><div class="desc">Credenciales desde secrets</div></div>', unsafe_allow_html=True)
    if smtp_configured:
        st.success(f"✅ SMTP: {smtp_cfg['server']}:{smtp_cfg['port']} · {smtp_cfg['username']}")
    else:
        st.warning("⚠️ No se encontraron credenciales SMTP en secrets.\n\nConfigura `[smtp]` con server, port, username y password.")

    st.markdown('<div class="sidebar-section"><span class="icon">📁</span><span class="label">Datos</span><div class="desc">Carga tu Excel de Litigio</div></div>', unsafe_allow_html=True)
    uploaded = st.file_uploader("Archivo Excel", type=['xlsx','xls'], label_visibility="collapsed")

    st.markdown('<div class="sidebar-section"><span class="icon">⚙️</span><span class="label">Fecha</span><div class="desc">Fecha de referencia</div></div>', unsafe_allow_html=True)
    fecha_ref = st.date_input("Referencia", value=datetime.now().date(), label_visibility="collapsed")

    st.markdown('<div class="sidebar-section"><span class="icon">🔬</span><span class="label">Modo prueba</span><div class="desc">Envía a un solo correo</div></div>', unsafe_allow_html=True)
    test_mode = st.checkbox("", label_visibility="collapsed")
    test_email = st.text_input("Correo de prueba", placeholder="test@email.com", label_visibility="collapsed") if test_mode else None

    st.markdown("---")
    col1, col2 = st.columns(2)
    with col1:
        enviar_reales = st.button("📨 Enviar", type="primary", use_container_width=True)
    with col2:
        simular = st.button("📄 Simular", use_container_width=True)
    st.markdown("---")
    st.caption("🔒 TLS seguro · Sin almacenamiento")

if uploaded is not None:
    df = pd.read_excel(uploaded)

    st.markdown('<div style="font-weight:700; font-size:20px; margin-bottom:16px;">📊 Resumen de datos</div>', unsafe_allow_html=True)

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.markdown(f'<div class="metric-container metric-blue"><div class="metric-value">{len(df)}</div><div class="metric-label">Registros</div></div>', unsafe_allow_html=True)

    if 'Case Status' in df.columns:
        rfe_count = df['Case Status'].astype(str).str.upper().str.contains('RFE', na=False).sum()
        with c2:
            st.markdown(f'<div class="metric-container metric-yellow"><div class="metric-value">{rfe_count}</div><div class="metric-label">RFE</div></div>', unsafe_allow_html=True)

    if 'Deadline' in df.columns:
        df_temp = df.copy()
        df_temp['Days_Until'] = df_temp['Deadline'].apply(lambda x: calcular_dias_hasta_deadline(x, fecha_ref))
        late = ((df_temp['Days_Until'] < 0) & (df_temp['Days_Until'] >= -DAYS_AFTER)).sum()
        with c3:
            st.markdown(f'<div class="metric-container metric-red"><div class="metric-value">{late}</div><div class="metric-label">Late</div></div>', unsafe_allow_html=True)
        ontime = ((df_temp['Days_Until'] >= 0) & (df_temp['Days_Until'] <= DAYS_BEFORE)).sum()
        with c4:
            st.markdown(f'<div class="metric-container metric-green"><div class="metric-value">{ontime}</div><div class="metric-label">On Time</div></div>', unsafe_allow_html=True)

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

            st.markdown("---")
            st.markdown('<div style="font-weight:700; font-size:20px;">📋 Resultados</div>', unsafe_allow_html=True)

            for err in errores:
                st.markdown(f'<div class="result-error">{err}</div>', unsafe_allow_html=True)
            for res in resultados:
                cls = "result-success" if res.startswith("✅") else ("result-error" if res.startswith("❌") else "result-info")
                st.markdown(f'<div class="{cls}">{res}</div>', unsafe_allow_html=True)

            if enviar_reales and not errores:
                st.balloons()
                st.success("🎉 Proceso completado")

else:
    st.markdown(f"""
    <div style="text-align:center; padding:100px 30px; background:{colors['card_bg']}; border-radius:14px; border:2px dashed {colors['card_border']};">
        <div style="font-size:72px; margin-bottom:24px;">📂</div>
        <h2 style="font-weight:800; margin:0; font-size:28px;">Carga tu archivo Excel de Litigio</h2>
        <p style="margin:12px 0 0 0; font-size:17px;">Sube el archivo con los casos para generar alertas de vencimiento</p>
    </div>
    """, unsafe_allow_html=True)

st.markdown(f"""
<div class="footer">
    <strong>Litigation Alert System</strong> · Data &amp; Efficiency Team
    <br>© {datetime.now().year} Community Law Group
</div>
""", unsafe_allow_html=True)
