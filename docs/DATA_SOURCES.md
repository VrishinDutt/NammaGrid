# NammaGrid Data Sources

NammaGrid supports three data modes:

1. Demo Simulation Mode
   - Uses built-in synthetic Malleshwaram demand profiles.

2. Real Aggregate Mode
   - Uses public BESCOM/Bengaluru aggregate electricity consumption data placed in data/raw/.

3. Hybrid Calibrated Mode
   - Uses real aggregate data to calibrate Malleshwaram-local synthetic zone simulation.

Important limitation:
NammaGrid does not claim live Malleshwaram feeder, transformer, or household smart-meter data unless such files are explicitly provided. Public aggregate data is used for calibration and context.
