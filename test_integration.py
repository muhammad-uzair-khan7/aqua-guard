
from services.data_service import WaterNetworkDataService

service = WaterNetworkDataService()

print("\nDATA SOURCE:")
print(service.get_data_source_banner())

print("\nSENSOR METADATA:")
metadata = service.get_sensor_metadata()
print(metadata.shape)
print(metadata["sensor_type"].value_counts())

print("\nTELEMETRY:")
telemetry = service.get_telemetry_dataframe()
print(telemetry.shape)
print(telemetry.head())

print("\nMODEL ALERTS:")
alerts = service.get_model_alerts()
print(alerts.shape)
print(alerts[[
    "alert_id",
    "detected_at",
    "anomaly_score",
    "severity"
]])

print("\nNETWORK KPIs:")
print(service.get_network_kpis())

print("\nZONE SUMMARY:")
print(service.get_zone_summary())
