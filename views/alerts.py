from __future__ import annotations

from datetime import datetime

import pandas as pd
import streamlit as st

from services.data_service import WaterNetworkDataService
from services.incident_service import IncidentService
from services.notification_service import AlertSettings, NotificationService
from utils.ui_components import render_kpi_card, render_page_header

STATUS_TEXT = {"sent": "Sent", "test": "Test only", "failed": "Failed", "skipped": "Not sent"}


def render_alerts(data: WaterNetworkDataService, incidents: IncidentService) -> None:
    render_page_header("Alert messages", "Alert messages, and a record of every one.")
    try:
        settings = AlertSettings.load()
    except ValueError as problem:
        st.error(f"A number in the .env file is not valid: {problem}")
        return
    live = settings.mode == "live"
    cards = [
        ("Mode", "Live" if live else "Test", "Real messages are sent" if live else "Nothing is sent"),
        ("Email", "Ready" if not settings.email_missing else "Not set up",
         f"{len(settings.email_to)} recipient(s)"),
        ("WhatsApp", "Off", "Email is used alone") if not settings.whatsapp_on else
        ("WhatsApp", "Ready" if not settings.whatsapp_missing else "Not set up",
         f"{len(settings.whatsapp_to)} recipient(s)"),
        ("Repeat limit", f"{settings.quiet_hours:g} hours", "Quiet time before the same alert repeats"),
    ]
    for column, card in zip(st.columns(4), cards):
        with column:
            render_kpi_card(*card)
    if settings.whatsapp_on and not settings.whatsapp_missing and not settings.whatsapp_template:
        st.warning("No WhatsApp template is set. Alerts only arrive on phones that wrote to your number "
                   "in the last 24 hours. `.env.example` explains how to add a template.")

    missing = settings.email_missing + (settings.whatsapp_missing if settings.whatsapp_on else [])
    with st.expander("How to set this up", expanded=bool(missing)):
        st.markdown(
            "1. In the AquaGuard folder, copy `.env.example` and name the copy `.env`.\n"
            "2. Open `.env` in a text editor and fill it in. The notes in the file explain each value.\n"
            "3. Come back here and send a test message to check it in test mode.\n"
            "4. Change `ALERT_MODE=test` to `ALERT_MODE=live`, then send a test message again."
        )
        if missing:
            st.caption("Still empty: " + ", ".join(missing))

    label = "Send a real test message now" if live else "Write a test message to the log"
    if st.button(label, type="primary"):
        results = NotificationService(incidents.db, settings).notify(
            f"manual-{datetime.now():%Y%m%d%H%M%S}",
            "AquaGuard test message",
            "This is a test of the AquaGuard alerts. No action is needed.",
        )
        for item in results:
            text = f"{item['channel'].capitalize()} to {item['recipient']}: {item['detail']}"
            (st.success if item["status"] in ("sent", "test") else st.error)(text)
        if live:
            st.caption("Accepted does not mean delivered. Check the phone and the inbox.")

    st.subheader("Log")
    rows = incidents.db.get_notifications()
    if not rows:
        st.info("No messages yet. Start the monitor to see one.")
        return
    table = pd.DataFrame(rows)
    table["status"] = table["status"].map(STATUS_TEXT)
    table["channel"] = table["channel"].map({"email": "Email", "whatsapp": "WhatsApp"})
    st.dataframe(
        table[["created_at", "status", "channel", "recipient", "subject", "detail"]].rename(
            columns={"created_at": "Time", "status": "Result", "channel": "Channel",
                     "recipient": "To", "subject": "Subject", "detail": "Detail"}),
        hide_index=True, width="stretch",
    )
    chosen = st.selectbox("Read a message", table.index,
                          format_func=lambda i: f"{table.loc[i, 'created_at']} {table.loc[i, 'subject']}")
    st.code(table.loc[chosen, "body"], language=None, wrap_lines=True)
