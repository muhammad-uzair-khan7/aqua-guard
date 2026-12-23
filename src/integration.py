
from inference import AquaGuardEngine
from risk_scoring import calculate_risk
from incident_detection import identify_incidents


class AquaGuardPipeline:

    def __init__(self, deployment_root=None):

        self.engine = AquaGuardEngine(
            deployment_root
        )

    def run(self, sensor_frame):

        predictions = self.engine.predict(
            sensor_frame
        )

        risk_predictions = calculate_risk(
            predictions,
            self.engine.config
        )

        observations, incidents = identify_incidents(
            risk_predictions,
            self.engine.config
        )

        latest = observations.iloc[-1]

        summary = {
            "Timestamp": str(latest["Timestamp"]),

            "Risk_Score":
                float(latest["Risk_Score"]),

            "Risk_Level":
                str(latest["Risk_Level"]),

            "Elevated_Leakage_Probability":
                float(
                    latest["Elevated_Leakage_Probability"]
                ),

            "Predicted_Leakage_Magnitude":
                float(
                    latest["Predicted_Leakage_Magnitude"]
                ),

            "Persistent_Alert":
                bool(latest["Persistent_Alert"]),

            "Model_Version":
                self.engine.config["model_version"],

            "Deployment_Status":
                "Development prototype"
        }

        return {
            "summary": summary,
            "observations": observations,
            "incidents": incidents
        }
