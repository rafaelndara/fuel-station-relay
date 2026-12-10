# Fuel station relay (YFC01 -> Google Sheets)

Runs every 10 minutes on GitHub Actions: logs in to the portal, pulls the dispensing records and sends them to the "Singapore Fuel Data" sheet.

Run manually or backfill: Actions tab > Fuel station sync > Run workflow (set "Days to pull", e.g. 60).
