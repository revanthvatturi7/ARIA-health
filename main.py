import os
import sys
from dotenv import load_dotenv

load_dotenv()

# Check API key first
if not os.getenv("ANTHROPIC_API_KEY"):
    print("ERROR: ANTHROPIC_API_KEY not found in .env file")
    sys.exit(1)

from ingestion.cms_loader import CMSDataLoader
from detection.anomaly_detector import HealthcareAnomalyDetector
from claude_layer.report_generator import ARIAReportGenerator


def run():
    print("\n" + "="*50)
    print("  ARIA-Health — Starting...")
    print("="*50 + "\n")

    # Step 1 — Load Data
    print("[Step 1] Loading healthcare claims data...")
    loader = CMSDataLoader()
    loader.generate_data(n_records=200000)
    loader.compute_daily_metrics()

    print("\nRegion Summary:")
    print(loader.get_summary().to_string(index=False))

    # Step 2 — Detect Anomaly
    print("\n[Step 2] Scanning for anomalies...")
    detector = HealthcareAnomalyDetector()
    anomaly = detector.get_worst_anomaly()

    if not anomaly:
        print("All regions normal. No action needed.")
        return

    # Step 3 — Get Supporting Data
    print(f"\n[Step 3] Pulling data for {anomaly['region']} region...")
    context = detector.get_supporting_data(anomaly['region'])

    # Step 4 — Claude Report
    print("\n[Step 4] Generating Claude report...")
    reporter = ARIAReportGenerator()
    report = reporter.generate_report(anomaly, context)

    print("\n" + "="*50)
    print(report)
    print("="*50)

    # Save report
    filename = f"reports/aria_{anomaly['region'].lower()}_{anomaly['anomaly_date']}.md"
    with open(filename, 'w') as f:
        f.write(report)
    print(f"\n[ARIA] Report saved → {filename}")


if __name__ == "__main__":
    run()