import pandas as pd
import duckdb
from prophet import Prophet
import warnings
warnings.filterwarnings('ignore')


class HealthcareAnomalyDetector:
    def __init__(self, db_path="aria_health.duckdb"):
        self.conn = duckdb.connect(db_path)

    def scan_all_regions(self):
        """
        Runs Prophet on every region's approval rate time series.
        Prophet learns what "normal" looks like, then flags anything
        that falls below the expected range.
        Returns list of anomalies sorted by severity — worst first.
        """
        df = self.conn.execute("""
            SELECT metric_date AS ds, approval_rate AS y, region
            FROM metrics_daily
            WHERE total_claims >= 15
            ORDER BY metric_date
        """).df()

        anomalies = []

        for region in df['region'].unique():
            region_df = df[df['region'] == region][['ds', 'y']].copy()

            if len(region_df) < 14:
                continue

            # Prophet learns the pattern
            model = Prophet(
                changepoint_prior_scale=0.05,
                weekly_seasonality=True,
                daily_seasonality=False,
                interval_width=0.95,
            )
            model.fit(region_df)
            forecast = model.predict(region_df)

            # Compare actual vs expected
            merged = region_df.merge(
                forecast[['ds', 'yhat', 'yhat_lower', 'yhat_upper']], on='ds'
            )

            # Find days where actual dropped below lower bound
            bad_days = merged[merged['y'] < merged['yhat_lower']].copy()

            if bad_days.empty:
                continue

            # Pick the worst day
            worst = bad_days.loc[(bad_days['y'] - bad_days['yhat']).abs().idxmax()]

            anomalies.append({
                'region':        region,
                'anomaly_date':  str(worst['ds'])[:10],
                'actual':        round(float(worst['y']), 2),
                'expected':      round(float(worst['yhat']), 2),
                'lower_bound':   round(float(worst['yhat_lower']), 2),
                'deviation':     round(float(worst['yhat']) - float(worst['y']), 2),
                'severity':      round(
                    (float(worst['yhat']) - float(worst['y'])) /
                    max(float(worst['yhat']), 1) * 100, 1),
                'anomaly_days':  len(bad_days),
            })

        # Worst anomaly first
        return sorted(anomalies, key=lambda x: x['severity'], reverse=True)

    def get_worst_anomaly(self):
        """Returns single worst anomaly across all regions"""
        results = self.scan_all_regions()

        if not results:
            print("[ARIA] No anomalies found — all regions normal")
            return None

        worst = results[0]
        print(f"\n[ARIA] ANOMALY FOUND!")
        print(f"       Region      : {worst['region']}")
        print(f"       Approval rate: {worst['actual']}% (expected {worst['expected']}%)")
        print(f"       Severity     : -{worst['deviation']:.1f} points below normal")
        print(f"       Anomaly days : {worst['anomaly_days']} days affected")
        return worst

    def get_supporting_data(self, region):
        """
        Pulls extra data for Claude to analyze —
        weekly trends, suspicious providers, diagnosis code patterns
        """

        weekly = self.conn.execute(f"""
            SELECT
                DATE_TRUNC('week', service_date)  AS week,
                COUNT(*)                           AS total_claims,
                ROUND(AVG(CASE WHEN claim_status='APPROVED'
                          THEN 100.0 ELSE 0.0 END), 1) AS approval_rate,
                ROUND(AVG(claim_amount), 0)        AS avg_claim_amount,
                COUNT(DISTINCT provider_id)        AS unique_providers
            FROM claims
            WHERE region = '{region}'
            GROUP BY 1
            ORDER BY 1 DESC
            LIMIT 12
        """).df().to_dict('records')

        # Providers with lowest approval rates — fraud doctors will appear here
        providers = self.conn.execute(f"""
            SELECT
                provider_id,
                COUNT(*) AS total_claims,
                ROUND(AVG(CASE WHEN claim_status='APPROVED'
                          THEN 100.0 ELSE 0.0 END), 1) AS approval_rate,
                ROUND(AVG(claim_amount), 0)             AS avg_claim_amount
            FROM claims
            WHERE region = '{region}'
            GROUP BY provider_id
            HAVING COUNT(*) >= 20
            ORDER BY approval_rate ASC
            LIMIT 10
        """).df().to_dict('records')

        # ICD-10 diagnosis code distribution
        icd10 = self.conn.execute(f"""
            SELECT
                icd10_code,
                icd10_category,
                COUNT(*) AS claims,
                ROUND(AVG(claim_amount), 0) AS avg_amount
            FROM claims
            WHERE region = '{region}'
            GROUP BY 1, 2
            ORDER BY 3 DESC
            LIMIT 10
        """).df().to_dict('records')

        return {
            'weekly_trends':     weekly,
            'suspicious_providers': providers,
            'icd10_breakdown':   icd10,
        }