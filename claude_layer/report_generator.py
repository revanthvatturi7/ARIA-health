import anthropic
import json
import os
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()


class ARIAReportGenerator:
    def __init__(self):
        self.client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))

    def generate_report(self, anomaly, context):
        """
        Sends anomaly data + supporting context to Claude.
        Claude reads everything and writes a plain English
        executive report — what happened, why, what to do next.
        """

        prompt = f"""You are ARIA-Health, an autonomous healthcare intelligence agent.
Hospital CFOs and compliance teams rely on your reports to act immediately.

ANOMALY DETECTED
================
Region:        {anomaly['region']}
Metric:        Claim Approval Rate
Actual:        {anomaly['actual']}%
Expected:      {anomaly['expected']}%
Severity:      -{anomaly['deviation']:.1f} percentage points below normal
Days affected: {anomaly['anomaly_days']} days

WEEKLY TRENDS
=============
{json.dumps(context['weekly_trends'][:8], indent=2, default=str)}

PROVIDERS WITH LOWEST APPROVAL RATES
=====================================
{json.dumps(context['suspicious_providers'][:5], indent=2, default=str)}

ICD-10 DIAGNOSIS CODE BREAKDOWN
================================
{json.dumps(context['icd10_breakdown'][:5], indent=2, default=str)}

Write this exact report — be specific, use numbers, no vague language:

## ARIA-Health Alert — {anomaly['region']} Region

**Severity:** [Critical / High / Medium]
**Date:** {datetime.now().strftime('%B %d, %Y')}

### What Happened
[2 sentences — specific numbers, what dropped, when]

### Root Cause
[2-3 sentences — name specific providers or patterns you see in the data]

### Evidence
- [Bullet 1 with specific number]
- [Bullet 2 with specific number]
- [Bullet 3 with specific number]

### Financial Impact
[Estimate revenue loss — show your math]

### Immediate Actions
1. [Specific action — who does it — by when]
2. [Specific action — who does it — by when]
3. [Specific action — who does it — by when]

---
*ARIA-Health · {datetime.now().strftime('%Y-%m-%d %H:%M')}*"""

        response = self.client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=1000,
            messages=[{"role": "user", "content": prompt}]
        )

        return response.content[0].text