import sqlite3
from pathlib import Path
from datetime import date

import pandas as pd
import streamlit as st
import plotly.graph_objects as go

# =========================
# 1. Základní nastavení
# =========================
st.set_page_config(
    page_title="Tréninkový deník",
    page_icon="🚴",
    layout="wide"
)

DB_PATH = "treninkovy_denik.db"

METRIC_CONFIG = {
    "VPI": {
        "column": "VPI",
        "label": "VPI",
        "unit": "",
        "decimals": 0,
        "color": "#0F172A"
    },
    "Kilometry": {
        "column": "Kilometry",
        "label": "Kilometry",
        "unit": " km",
        "decimals": 1,
        "color": "#2563EB"
    },
    "Čas": {
        "column": "Celkovy_cas_hod",
        "label": "Čas",
        "unit": " h",
        "decimals": 2,
        "color": "#7C3AED"
    },
    "Nastoupáno": {
        "column": "Nastoupano",
        "label": "Nastoupáno",
        "unit": " m",
        "decimals": 0,
        "color": "#059669"
    },
    "Sestoupáno": {
        "column": "Sestoupano",
        "label": "Sestoupáno",
        "unit": " m",
        "decimals": 0,
        "color": "#DC2626"
    }
}


# =========================
# 2. Databáze
# =========================
def get_connection():
    return sqlite3.connect(DB_PATH, check_same_thread=False)


def init_db():
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS jizdy (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            datum TEXT NOT NULL,
            kolo TEXT NOT NULL,
            kilometry REAL NOT NULL DEFAULT 0,
            nastoupano REAL NOT NULL DEFAULT 0,
            sestoupano REAL NOT NULL DEFAULT 0,
            cas_hod REAL NOT NULL DEFAULT 0,
            cas_min REAL NOT NULL DEFAULT 0,
            poznamka TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    conn.close()


def insert_ride(datum, kolo, kilometry, nastoupano, sestoupano, cas_hod, cas_min, poznamka):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO jizdy (
            datum, kolo, kilometry, nastoupano, sestoupano, cas_hod, cas_min, poznamka
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        str(datum),
        str(kolo).strip().upper(),
        float(kilometry),
        float(nastoupano),
        float(sestoupano),
        float(cas_hod),
        float(cas_min),
        str(poznamka).strip()
    ))
    conn.commit()
    conn.close()


def delete_ride(ride_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM jizdy WHERE id = ?", (int(ride_id),))
    conn.commit()
    conn.close()


def load_rides_from_db():
    conn = get_connection()
    df = pd.read_sql_query("SELECT * FROM jizdy ORDER BY datum ASC, id ASC", conn)
    conn.close()
    return df


def count_rides():
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM jizdy")
    count = cur.fetchone()[0]
    conn.close()
    return count


def import_csv_to_db(csv_file):
    data = pd.read_csv(csv_file, sep=';', decimal=',')

    data['Datum'] = pd.to_datetime(data['Datum'], dayfirst=True, errors='coerce').dt.date
    data = data.dropna(subset=['Datum'])

    numeric_cols = ['Kilometry', 'Nastoupano', 'Sestoupano', 'Cas_min', 'Cas_hod']
    for col in numeric_cols:
        data[col] = pd.to_numeric(data[col], errors='coerce')

    data[numeric_cols] = data[numeric_cols].fillna(0)
    data['Kolo'] = data['Kolo'].astype(str).str.strip().str.upper()
    data['Poznamka'] = data['Poznamka'] if 'Poznamka' in data.columns else ''

    conn = get_connection()
    cur = conn.cursor()

    inserted = 0
    for _, row in data.iterrows():
        cur.execute("""
            INSERT INTO jizdy (
                datum, kolo, kilometry, nastoupano, sestoupano, cas_hod, cas_min, poznamka
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            str(row['Datum']),
            row['Kolo'],
            float(row['Kilometry']),
            float(row['Nastoupano']),
            float(row['Sestoupano']),
            float(row['Cas_hod']),
            float(row['Cas_min']),
            str(row['Poznamka']) if pd.notna(row['Poznamka']) else ''
        ))
        inserted += 1

    conn.commit()
    conn.close()
    return inserted


# =========================
# 3. Transformace dat
# =========================
def compute_metrics(df):
    if df.empty:
        return df

    df = df.copy()

    df['Datum'] = pd.to_datetime(df['datum'], errors='coerce').dt.normalize()
    df = df.dropna(subset=['Datum'])

    rename_map = {
        'id': 'ID',
        'kolo': 'Kolo',
        'kilometry': 'Kilometry',
        'nastoupano': 'Nastoupano',
        'sestoupano': 'Sestoupano',
        'cas_hod': 'Cas_hod',
        'cas_min': 'Cas_min',
        'poznamka': 'Poznamka'
    }
    df = df.rename(columns=rename_map)

    numeric_cols = ['Kilometry', 'Nastoupano', 'Sestoupano', 'Cas_hod', 'Cas_min']
    for col in numeric_cols:
        df[col] = pd.to_numeric(df[col], errors='coerce').fillna(0)

    df['Kolo'] = df['Kolo'].astype(str).str.strip().str.upper()
    df['Celkovy_cas_hod'] = ((df['Cas_hod'] * 60) + df['Cas_min']) / 60
    df['Koeficient'] = df['Kolo'].apply(lambda x: 1.5 if x == 'F' else 1.0)

    df['K_int'] = df.apply(
        lambda row: row['Kilometry'] / row['Celkovy_cas_hod'] if row['Celkovy_cas_hod'] > 0 else 0,
        axis=1
    )

    df['VPI'] = (
        (df['Kilometry'] + (df['Nastoupano'] / 10) + (df['Sestoupano'] / 50))
        * df['Koeficient']
        * df['K_int']
        / 10
    )

    return df.sort_values(['Datum', 'ID']).reset_index(drop=True)


def prepare_daily_trends(df, metric_col, trend_window):
    rides = df.copy()

    if metric_col == "VPI":
        rides = rides[rides['VPI'] > 0].copy()

    if rides.empty:
        empty_series = pd.Series(dtype=float)
        return rides, empty_series, empty_series, empty_series

    daily_metric = (
        rides.groupby('Datum', as_index=True)[metric_col]
        .sum()
        .asfreq('D', fill_value=0)
    )

    trend = daily_metric.rolling(window=trend_window, min_periods=1).mean()
    trend_long = daily_metric.rolling(window=max(trend_window * 2, 14), min_periods=1).mean()

    return rides, daily_metric, trend, trend_long


def format_value(value, decimals=0, unit=""):
    return f"{value:,.{decimals}f}".replace(",", " ").replace(".", ",") + unit


# =========================
# 4. Graf
# =========================
def make_figure(rides, daily_metric, trend, trend_long, metric_cfg, trend_window):
    fig = go.Figure()
    rides = rides.copy()

    rides['hover_text'] = (
        "Datum: " + rides['Datum'].dt.strftime('%d.%m.%Y') + "<br>" +
        "Kolo: " + rides['Kolo'] + "<br>" +
        "VPI: " + rides['VPI'].round(0).astype(str) + "<br>" +
        "Kilometry: " + rides['Kilometry'].round(1).astype(str) + " km<br>" +
        "Čas: " + rides['Celkovy_cas_hod'].round(2).astype(str) + " h<br>" +
        "Nastoupáno: " + rides['Nastoupano'].round(0).astype(str) + " m<br>" +
        "Sestoupáno: " + rides['Sestoupano'].round(0).astype(str) + " m<br>" +
        "Poznámka: " + rides['Poznamka'].fillna('').astype(str)
    )

    bar_colors = rides['Kolo'].map({'F': '#2563EB', 'G': '#94A3B8'}).fillna('#CBD5E1')

    fig.add_trace(go.Bar(
        x=rides['Datum'],
        y=rides[metric_cfg['column']],
        name='Jednotlivé jízdy',
        marker=dict(color=bar_colors),
        opacity=0.78,
        customdata=rides['hover_text'],
        hovertemplate='%{customdata}<extra></extra>'
    ))

    fig.add_trace(go.Scatter(
        x=trend_long.index,
        y=trend_long.values,
        mode='lines',
        name='Dlouhodobý trend',
        line=dict(color='#94A3B8', width=2),
        hovertemplate=(
            'Datum: %{x|%d.%m.%Y}<br>'
            f'Trend: %{{y:.{metric_cfg["decimals"]}f}}{metric_cfg["unit"]}<extra></extra>'
        )
    ))

    fig.add_trace(go.Scatter(
        x=trend.index,
        y=trend.values,
        mode='lines',
        name=f'{trend_window}denní trend',
        line=dict(color=metric_cfg['color'], width=3),
        hovertemplate=(
            'Datum: %{x|%d.%m.%Y}<br>'
            f'Trend: %{{y:.{metric_cfg["decimals"]}f}}{metric_cfg["unit"]}<extra></extra>'
        )
    ))

    if not trend.empty:
        fig.add_trace(go.Scatter(
            x=[trend.index[-1]],
            y=[trend.iloc[-1]],
            mode='markers+text',
            name='Aktuálně',
            marker=dict(color='#E11D48', size=10),
            text=[format_value(trend.iloc[-1], metric_cfg['decimals'], metric_cfg['unit'])],
            textposition='top right',
            hovertemplate=(
                'Datum: %{x|%d.%m.%Y}<br>'
                f'Aktuální trend: %{{y:.{metric_cfg["decimals"]}f}}{metric_cfg["unit"]}<extra></extra>'
            )
        ))

    if not rides.empty:
        max_idx = rides[metric_cfg['column']].idxmax()
        max_date = rides.loc[max_idx, 'Datum']
        max_value = rides.loc[max_idx, metric_cfg['column']]

        fig.add_trace(go.Scatter(
            x=[max_date],
            y=[max_value],
            mode='markers+text',
            name='Maximum',
            marker=dict(color='#F59E0B', size=10),
            text=[format_value(max_value, metric_cfg['decimals'], metric_cfg['unit'])],
            textposition='bottom right',
            hovertemplate=(
                'Datum: %{x|%d.%m.%Y}<br>'
                f'Maximum: %{{y:.{metric_cfg["decimals"]}f}}{metric_cfg["unit"]}<extra></extra>'
            )
        ))

    show_slider = len(daily_metric) > 45

    fig.update_layout(
        template='plotly_white',
        height=560,
        margin=dict(l=30, r=20, t=30, b=20),
        barmode='overlay',
        hovermode='x unified',
        legend=dict(
            orientation='h',
            yanchor='bottom',
            y=1.02,
            xanchor='left',
            x=0
        ),
        xaxis=dict(
            title='Datum',
            showgrid=False,
            rangeslider=dict(visible=show_slider),
            rangeselector=dict(
                buttons=[
                    dict(count=1, label='1m', step='month', stepmode='backward'),
                    dict(count=3, label='3m', step='month', stepmode='backward'),
                    dict(count=6, label='6m', step='month', stepmode='backward'),
                    dict(step='year', stepmode='todate', label='YTD'),
                    dict(step='all', label='Vše')
                ]
            ) if show_slider else None
        ),
        yaxis=dict(
            title=metric_cfg['label'] + (f" ({metric_cfg['unit'].strip()})" if metric_cfg['unit'] else ""),
            gridcolor='#E5E7EB',
            zeroline=False
        )
    )

    return fig


# =========================
# 5. Inicializace
# =========================
init_db()

# =========================
# 6. Sidebar
# =========================
st.sidebar.title("Nastavení")

selected_metric = st.sidebar.selectbox(
    "Zvolená metrika",
    options=list(METRIC_CONFIG.keys()),
    index=0
)

trend_window = st.sidebar.selectbox(
    "Délka hlavního trendu",
    options=[7, 14, 30],
    index=0
)

st.sidebar.divider()
st.sidebar.subheader("Import CSV")

uploaded_csv = st.sidebar.file_uploader(
    "Nahraj původní CSV soubor",
    type=["csv"]
)

if uploaded_csv is not None:
    if st.sidebar.button("Importovat CSV do databáze"):
        try:
            inserted = import_csv_to_db(uploaded_csv)
            st.sidebar.success(f"Importováno {inserted} záznamů.")
            st.cache_data.clear()
            st.rerun()
        except Exception as e:
            st.sidebar.error(f"Chyba při importu: {e}")

# =========================
# 7. Načtení dat
# =========================
raw_df = load_rides_from_db()
data = compute_metrics(raw_df)

# =========================
# 8. Header
# =========================
st.title("Kolokomputer2.0 - Tréninkový deník")
st.caption("SQLite úložiště, formulář pro zadávání jízd a interaktivní dashboard")

tab1, tab2, tab3 = st.tabs(["Dashboard", "Přidat jízdu", "Správa dat"])

# =========================
# 9. Dashboard
# =========================
with tab1:
    if data.empty:
        st.info("Databáze je zatím prázdná. Přidej první jízdu nebo importuj CSV.")
    else:
        min_date = data['Datum'].min().date()
        max_date = data['Datum'].max().date()

        colf1, colf2 = st.columns([2, 1])

        with colf1:
            date_range = st.date_input(
                "Rozsah dat",
                value=(min_date, max_date),
                min_value=min_date,
                max_value=max_date
            )

        with colf2:
            kolo_options = sorted(data['Kolo'].dropna().unique().tolist())
            selected_kola = st.multiselect(
                "Typ kola",
                options=kolo_options,
                default=kolo_options
            )

        if isinstance(date_range, tuple) and len(date_range) == 2:
            start_date, end_date = date_range
        else:
            start_date, end_date = min_date, max_date

        filtered = data[
            (data['Datum'].dt.date >= start_date) &
            (data['Datum'].dt.date <= end_date)
        ].copy()

        if selected_kola:
            filtered = filtered[filtered['Kolo'].isin(selected_kola)]

        metric_cfg = METRIC_CONFIG[selected_metric]
        metric_col = metric_cfg['column']

        rides, daily_metric, trend, trend_long = prepare_daily_trends(filtered, metric_col, trend_window)

        if rides.empty:
            st.warning("Pro zvolený filtr nejsou k dispozici žádná data.")
        else:
            col1, col2, col3, col4, col5 = st.columns(5)

            total_rides = len(rides)
            avg_metric = rides[metric_col].mean()
            max_metric = rides[metric_col].max()
            sum_metric = rides[metric_col].sum()
            sum_hours = rides['Celkovy_cas_hod'].sum()

            col1.metric("Jízdy", f"{total_rides}")
            col2.metric("Průměr", format_value(avg_metric, metric_cfg['decimals'], metric_cfg['unit']))
            col3.metric("Maximum", format_value(max_metric, metric_cfg['decimals'], metric_cfg['unit']))
            col4.metric("Součet", format_value(sum_metric, metric_cfg['decimals'], metric_cfg['unit']))
            col5.metric("Čas celkem", format_value(sum_hours, 1, " h"))

            fig = make_figure(rides, daily_metric, trend, trend_long, metric_cfg, trend_window)
            st.plotly_chart(fig, use_container_width=True)

            st.subheader("Filtrovaná data")

            table_cols = [
                'ID', 'Datum', 'Kolo', 'Kilometry', 'Nastoupano', 'Sestoupano',
                'Celkovy_cas_hod', 'K_int', 'VPI', 'Poznamka'
            ]

            table_df = rides[table_cols].copy()
            table_df['Datum'] = table_df['Datum'].dt.strftime('%d.%m.%Y')
            table_df['Kilometry'] = table_df['Kilometry'].round(1)
            table_df['Nastoupano'] = table_df['Nastoupano'].round(0)
            table_df['Sestoupano'] = table_df['Sestoupano'].round(0)
            table_df['Celkovy_cas_hod'] = table_df['Celkovy_cas_hod'].round(2)
            table_df['K_int'] = table_df['K_int'].round(2)
            table_df['VPI'] = table_df['VPI'].round(0)

            st.dataframe(table_df, use_container_width=True, hide_index=True)

            csv_export = table_df.to_csv(index=False).encode('utf-8-sig')
            st.download_button(
                label="Stáhnout filtrovaná data jako CSV",
                data=csv_export,
                file_name="treninkovy_denik_filtrovano.csv",
                mime="text/csv"
            )

# =========================
# 10. Přidat jízdu
# =========================
with tab2:
    st.subheader("Nová jízda")

    with st.form("add_ride_form", clear_on_submit=True):
        c1, c2 = st.columns(2)
        with c1:
            datum = st.date_input("Datum", value=date.today())
            kolo = st.selectbox("Typ kola", options=["F", "G"])
            kilometry = st.number_input("Kilometry", min_value=0.0, value=0.0, step=1.0)
            nastoupano = st.number_input("Nastoupáno (m)", min_value=0.0, value=0.0, step=10.0)
        with c2:
            sestoupano = st.number_input("Sestoupáno (m)", min_value=0.0, value=0.0, step=10.0)
            cas_hod = st.number_input("Čas - hodiny", min_value=0.0, value=0.0, step=1.0)
            cas_min = st.number_input("Čas - minuty", min_value=0.0, max_value=59.0, value=0.0, step=1.0)
            poznamka = st.text_input("Poznámka", value="")

        submitted = st.form_submit_button("Uložit jízdu")

        if submitted:
            if kilometry == 0 and nastoupano == 0 and sestoupano == 0 and cas_hod == 0 and cas_min == 0:
                st.warning("Aspoň jedna hodnota by měla být větší než nula.")
            else:
                insert_ride(datum, kolo, kilometry, nastoupano, sestoupano, cas_hod, cas_min, poznamka)
                st.success("Jízda byla uložena.")
                st.rerun()

# =========================
# 11. Správa dat
# =========================
with tab3:
    st.subheader("Správa záznamů")

    if data.empty:
        st.info("Zatím tu nejsou žádná data.")
    else:
        manage_df = data[['ID', 'Datum', 'Kolo', 'Kilometry', 'Nastoupano', 'Sestoupano', 'Cas_hod', 'Cas_min', 'VPI', 'Poznamka']].copy()
        manage_df['Datum'] = manage_df['Datum'].dt.strftime('%d.%m.%Y')
        manage_df['Kilometry'] = manage_df['Kilometry'].round(1)
        manage_df['Nastoupano'] = manage_df['Nastoupano'].round(0)
        manage_df['Sestoupano'] = manage_df['Sestoupano'].round(0)
        manage_df['VPI'] = manage_df['VPI'].round(0)

        st.dataframe(manage_df, use_container_width=True, hide_index=True)

        st.markdown("### Smazat záznam")
        ids = data['ID'].tolist()
        selected_id = st.selectbox("Vyber ID záznamu ke smazání", options=ids)

        record = data[data['ID'] == selected_id].iloc[0]
        st.write(
            f"Vybraný záznam: **{record['Datum'].strftime('%d.%m.%Y')}**, "
            f"kolo **{record['Kolo']}**, "
            f"**{record['Kilometry']:.1f} km**, "
            f"VPI **{record['VPI']:.0f}**"
        )

        if st.button("Smazat vybraný záznam", type="secondary"):
            delete_ride(selected_id)
            st.success("Záznam byl smazán.")
            st.rerun()
