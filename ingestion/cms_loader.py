import duckdb
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import random


class CMSDataLoader:
    def __init__(self, db_path="aria_health.duckdb"):
        self.conn = duckdb.connect(db_path)
        self._init_schema()
        print("[ARIA] Database connected")

    def _init_schema(self):
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS claims (
                claim_id        VARCHAR,
                provider_id     VARCHAR,
                patient_id      VARCHAR,
                service_date    DATE,
                claim_amount    DECIMAL(12,2),
                approved_amount DECIMAL(12,2),
                claim_status    VARCHAR,
                icd10_code      VARCHAR,
                icd10_category  VARCHAR,
                region          VARCHAR,
                state           VARCHAR,
                claim_type      VARCHAR
            )
        """)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS metrics_daily (
                metric_date      DATE,
                region           VARCHAR,
                approval_rate    DECIMAL(6,2),
                denial_rate      DECIMAL(6,2),
                avg_claim_amount DECIMAL(12,2),
                total_claims     INTEGER,
                total_revenue    DECIMAL(14,2),
                unique_providers INTEGER
            )
        """)
        print("[ARIA] Tables ready")

    def generate_data(self, n_records=200000, seed=42):
        """
        Generates 200,000 fake but realistic CMS Medicare claims.

        SECRET ANOMALY HIDDEN INSIDE:
        - 3 specific doctors in Southeast region
        - After March 1 2024, they start billing routine checkups
          at heart surgery prices
        - This causes their claims to get rejected heavily
        - Approval rate in Southeast drops from 94% to 61%
        - ARIA has to find this automatically
        """
        np.random.seed(seed)
        random.seed(seed)

        regions = {
            'Northeast': ['NY', 'MA', 'CT', 'NJ'],
            'Southeast': ['FL', 'GA', 'NC', 'SC'],
            'Midwest':   ['IL', 'OH', 'MI', 'IN'],
            'Southwest': ['TX', 'AZ', 'NM', 'OK'],
            'West':      ['CA', 'WA', 'OR', 'CO'],
        }

        icd10_map = {
            'I10': 'Hypertension',
            'E11': 'Type 2 Diabetes',
            'J44': 'COPD',
            'M54': 'Back Pain',
            'Z00': 'Routine Exam',        # fraud doctors use this code
            'I25': 'Ischemic Heart Disease',
            'F32': 'Depression',
            'K21': 'GERD',
            'Z12': 'Cancer Screening',
            'N18': 'Chronic Kidney Disease',
        }

        fraud_doctors  = {'PRV00087', 'PRV00142', 'PRV00203'}
        anomaly_start  = datetime(2024, 3, 1)
        base_date      = datetime(2024, 1, 1)
        icd10_codes    = list(icd10_map.keys())
        claim_types    = ['inpatient', 'outpatient', 'physician', 'dme']

        records = []
        for i in range(n_records):
            region   = random.choice(list(regions.keys()))
            state    = random.choice(regions[region])
            svc_date = base_date + timedelta(days=random.randint(0, 180))
            prov_id  = f"PRV{random.randint(1, 600):05d}"
            icd10    = random.choice(icd10_codes)
            amount   = round(random.uniform(300, 18000), 2)
            approved = random.random() < 0.94   # normal 94% approval

            # Inject fraud: 3 doctors, Southeast only, after March 1
            if (region == 'Southeast'
                    and svc_date >= anomaly_start
                    and prov_id in fraud_doctors):
                icd10    = 'Z00'     # billing routine exam
                amount   = round(random.uniform(8000, 18000), 2)  # at cardiac prices
                approved = random.random() < 0.28   # mostly rejected

            records.append({
                'claim_id':        f'CLM{i:09d}',
                'provider_id':     prov_id,
                'patient_id':      f'PAT{random.randint(1, 80000):07d}',
                'service_date':    svc_date.strftime('%Y-%m-%d'),
                'claim_amount':    amount,
                'approved_amount': round(amount * 0.85, 2) if approved else 0.0,
                'claim_status':    'APPROVED' if approved else 'DENIED',
                'icd10_code':      icd10,
                'icd10_category':  icd10_map.get(icd10, 'Other'),
                'region':          region,
                'state':           state,
                'claim_type':      random.choice(claim_types),
            })

        df = pd.DataFrame(records)
        self.conn.execute("DELETE FROM claims")
        self.conn.register('_tmp', df)
        self.conn.execute("INSERT INTO claims SELECT * FROM _tmp")
        self.conn.unregister('_tmp')
        print(f"[ARIA] Loaded {n_records:,} claims — fraud hidden in Southeast region")
        return df

    def compute_daily_metrics(self):
        """Calculates daily KPIs per region — approval rate, denial rate, revenue"""
        self.conn.execute("DELETE FROM metrics_daily")
        self.conn.execute("""
            INSERT INTO metrics_daily
            SELECT
                CAST(service_date AS DATE),
                region,
                ROUND(AVG(CASE WHEN claim_status='APPROVED' THEN 100.0 ELSE 0.0 END), 2),
                ROUND(AVG(CASE WHEN claim_status='DENIED'   THEN 100.0 ELSE 0.0 END), 2),
                ROUND(AVG(claim_amount), 2),
                COUNT(*),
                ROUND(SUM(approved_amount), 2),
                COUNT(DISTINCT provider_id)
            FROM claims
            GROUP BY CAST(service_date AS DATE), region
        """)
        print("[ARIA] Daily metrics computed")

    def get_summary(self):
        """Shows approval rate by region — Southeast will look suspicious"""
        return self.conn.execute("""
            SELECT
                region,
                ROUND(AVG(approval_rate), 2)       AS avg_approval_rate,
                ROUND(AVG(denial_rate), 2)         AS avg_denial_rate,
                SUM(total_claims)                  AS total_claims,
                ROUND(SUM(total_revenue)/1e6, 2)   AS revenue_millions
            FROM metrics_daily
            GROUP BY region
            ORDER BY avg_approval_rate ASC
        """).df()